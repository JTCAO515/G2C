import Foundation

/// Exhaustive 8-language selector helper used by Show Card, Allergy, Catalog Card, and Business Card layers.
/// No `default:` branch, so adding a language forces compile-time coverage.
enum LioShowCardI18n {
    static func text(
        _ language: LioLanguage,
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) -> String {
        switch language {
        case .english: en
        case .chinese: zh
        case .french: fr
        case .japanese: ja
        case .russian: ru
        case .spanish: es
        case .korean: ko
        case .german: de
        }
    }
}

/// Pure, macOS-testable voice selection plan for `LioShowCardSpeech`.
/// Keeps `zh-CN` for the local listener and maps the traveler's own button to BCP-47.
enum LioShowCardSpeechPlan {
    struct ButtonSpec: Equatable, Sendable {
        let title: String
        let text: String
        let locale: String
    }

    /// BCP-47 speech tag for each language's traveler-side button.
    /// Chinese users keep `en-US` as the second button so the two buttons never duplicate `zh-CN`.
    static func travelerSpeechLocale(for language: LioLanguage) -> String {
        switch language {
        case .english: "en-US"
        case .chinese: "en-US"
        case .french: "fr-FR"
        case .japanese: "ja-JP"
        case .russian: "ru-RU"
        case .spanish: "es-ES"
        case .korean: "ko-KR"
        case .german: "de-DE"
        }
    }

    static func readChineseTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Read Chinese",
            zh: "朗读中文",
            fr: "Lire en chinois",
            ja: "中国語で読み上げ",
            ru: "Озвучить по-китайски",
            es: "Leer en chino",
            ko: "중국어로 읽기",
            de: "Auf Chinesisch vorlesen"
        )
    }

    static func readEnglishTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Read English",
            zh: "朗读英文",
            fr: "Lire en anglais",
            ja: "英語で読み上げ",
            ru: "Озвучить по-английски",
            es: "Leer en inglés",
            ko: "영어로 읽기",
            de: "Auf Englisch vorlesen"
        )
    }

    static func readTravelerTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Read English",
            zh: "朗读英文",
            fr: "Lire en français",
            ja: "日本語で読み上げ",
            ru: "Озвучить по-русски",
            es: "Leer en español",
            ko: "한국어로 읽기",
            de: "Auf Deutsch vorlesen"
        )
    }

    /// Emits the local `zh-CN` button first and one non-duplicate button for the traveler.
    /// When `localized` is nil/blank for `fr/ja/ru/es/ko/de`, falls back to `english` with `en-US`
    /// so English text is never read by a non-English TTS voice.
    static func buttons(
        language: LioLanguage,
        chinese: String,
        english: String,
        localized: String? = nil
    ) -> [ButtonSpec] {
        let local = ButtonSpec(title: readChineseTitle(language), text: chinese, locale: "zh-CN")
        let trimmed = localized?.trimmingCharacters(in: .whitespacesAndNewlines)
        let hasLocalized = (trimmed?.isEmpty == false)
        let secondary: ButtonSpec
        switch language {
        case .chinese:
            secondary = ButtonSpec(title: readEnglishTitle(.chinese), text: english, locale: "en-US")
        case .english:
            secondary = ButtonSpec(
                title: readEnglishTitle(.english),
                text: hasLocalized ? trimmed! : english,
                locale: "en-US"
            )
        case .french, .japanese, .russian, .spanish, .korean, .german:
            if hasLocalized, let text = trimmed {
                secondary = ButtonSpec(
                    title: readTravelerTitle(language),
                    text: text,
                    locale: travelerSpeechLocale(for: language)
                )
            } else {
                secondary = ButtonSpec(title: readEnglishTitle(language), text: english, locale: "en-US")
            }
        }
        return [local, secondary]
    }
}

/// Review metadata for traveler-facing safety/medical disclaimers (I18N-03).
struct LioLocalizedSafetyCopy: Equatable, Sendable {
    let language: LioLanguage
    let text: String
    let nativeReviewed: Bool
}

/// What a show card says (#1572): Chinese for the person being shown, English/localized gloss so the traveller knows what it says.
/// The driver sign (#1550) is one kind of show card.
struct LioShowCardContent: Equatable, Sendable {
    enum Presentation: Equatable, Sendable {
        case general, driver, frontDesk, allergy

        var greeting: String? {
            switch self {
            case .general: "您好："
            case .driver: "师傅您好，请送我到："
            case .frontDesk: "您好，我想办理："
            case .allergy: nil
            }
        }
    }

    /// A card with nothing to show (an allergy card with nothing chosen yet).
    static let noFace = LioShowCardContent(mainZH: "")
    var hasFace: Bool { !mainZH.isEmpty }

    /// A short Chinese line above the main sentence, such as 请送我到这个火车站.
    var leadZH: String?
    /// The largest line.
    var mainZH: String
    /// Further Chinese lines, slightly smaller.
    var detailsZH: [String] = []
    /// The same request in English, small, for the traveller.
    var english: [String] = []
    /// A small note under the card, in both languages (the pharmacy cards carry their safety note here).
    var noteZH: String?
    var noteEN: String?
    var presentation: Presentation = .general
    /// Optional localized gloss lines for the traveller (dual-track: never rendered on the bright Chinese face).
    var gloss: [String] = []
    /// Language of `gloss` / `noteLocalized` (defaults to `.english` for backward compatibility).
    var glossLanguage: LioLanguage = .english
    /// Optional localized note for the traveller (dual-track: never rendered on the bright Chinese face).
    var noteLocalized: String? = nil

    /// Traveler-side gloss lines: returns `gloss` when populated, otherwise falls back safely to `english`.
    var travelerGloss: [String] { gloss.isEmpty ? english : gloss }
    /// Language of `travelerGloss` for VoiceOver/layout locale.
    var travelerGlossLanguage: LioLanguage { gloss.isEmpty ? .english : glossLanguage }
    /// Traveler-side note: returns `noteLocalized` when non-empty, otherwise falls back safely to `noteEN`.
    var travelerNote: String? {
        guard let noteLocalized, !noteLocalized.isEmpty else { return noteEN }
        return noteLocalized
    }
    /// Language of `travelerNote` for VoiceOver/layout locale.
    var travelerNoteLanguage: LioLanguage {
        guard let noteLocalized, !noteLocalized.isEmpty else { return .english }
        return glossLanguage
    }

    /// I18N-03: pharmacy disclaimer review status. Non-baseline languages remain `nativeReviewed = false` and fall back to reviewed `en` by default.
    static func pharmacyNoteDraft(_ language: LioLanguage) -> LioLocalizedSafetyCopy {
        let reviewed = (language == .english || language == .chinese)
        let text = LioShowCardI18n.text(
            language,
            en: "This card only describes my symptoms and what I am looking for; it is not a diagnosis. Please follow your doctor's advice and ask the pharmacist.",
            zh: "本卡只说明症状和需求，不是诊断。用药请遵医嘱、咨询药师。",
            fr: "Cette carte décrit uniquement mes symptômes et ce que je recherche ; ce n'est pas un diagnostic. Veuillez suivre l'avis de votre médecin et demander conseil au pharmacien.",
            ja: "このカードは症状と希望を伝えるもので、診断ではありません。医師の指示に従い、薬剤師にご相談ください。",
            ru: "Эта карточка описывает только симптомы и запрос; это не диагноз. Следуйте рекомендациям врача и проконсультируйтесь с фармацевтом.",
            es: "Esta tarjeta solo describe mis síntomas y lo que busco; no es un diagnóstico. Sigue las indicaciones de tu médico y consulta con el farmacéutico.",
            ko: "이 카드는 증상과 요청 사항만 설명하며 진단이 아니에요. 의사의 지시를 따르고 약사와 상담하세요.",
            de: "Diese Karte beschreibt nur meine Symptome und mein Anliegen; sie ist keine Diagnose. Bitte befolge ärztlichen Rat und frage in der Apotheke nach."
        )
        return LioLocalizedSafetyCopy(language: language, text: text, nativeReviewed: reviewed)
    }

    /// Returns the traveler-side pharmacy note; unreviewed languages fall back to reviewed `en` unless `allowUnreviewed` is true.
    static func pharmacyNote(for language: LioLanguage, allowUnreviewed: Bool = false) -> String {
        let draft = pharmacyNoteDraft(language)
        if draft.nativeReviewed || allowUnreviewed { return draft.text }
        return pharmacyNoteDraft(.english).text
    }

    /// The opening line and the main sentence on the visitor-facing side (R1 §7.12), so the card never greets twice
    /// (#2676). A lead line that already opens with 您好 (the meeting and menu cards) takes the opening line's place. A main
    /// sentence that opens with 您好， loses it and the opening line becomes the plain 您好：, as the front-desk cards did
    /// under 您好，我想办理：. The driver's opening line is its own request and keeps its wording.
    var brightFace: (greeting: String?, main: String) {
        let hello = "您好，"
        if presentation == .driver || presentation == .allergy { return (presentation.greeting, mainZH) }
        if leadZH?.hasPrefix("您好") == true || mainZH.hasPrefix("您好！") { return (nil, mainZH) }
        guard mainZH.hasPrefix(hello), mainZH.count > hello.count else { return (presentation.greeting, mainZH) }
        return (Presentation.general.greeting, String(mainZH.dropFirst(hello.count)))
    }

    var brightFaceClosing: String? {
        presentation == .allergy || detailsZH.contains("谢谢！") ? nil : "谢谢！"
    }

    static func driver(nameZH: String, nameEN: String?, addressZH: String?, requestZH: String?) -> Self {
        if let sanitized = LioDriverSignSanitizer.content(
            nameZH: nameZH,
            nameEN: nameEN,
            addressZH: addressZH,
            requestZH: requestZH
        ) {
            return sanitized
        }
        return Self(leadZH: nil, mainZH: "", detailsZH: [], english: [], presentation: .driver)
    }

    /// A phrase card (#1742, formerly the Phrase Cards tool): the Chinese sentence large, the English under it.
    static func phrase(_ phrase: LioTravelPhrase) -> Self {
        Self(mainZH: phrase.chinese, english: [phrase.english])
    }
}

/// The help cards (#1742, formerly Local Support's own help card page): one request each, Chinese large.
enum LioShowCardHelp: String, CaseIterable, Identifiable, Sendable {
    case assistance, interpreter, medical, police

    var id: Self { self }

    var identifier: String { "lio.support.help-card.message." + rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .assistance:
            LioShowCardI18n.text(language, en: "General help", zh: "一般求助", fr: "Aide générale", ja: "一般的な助け", ru: "Общая помощь", es: "Ayuda general", ko: "일반 도움", de: "Allgemeine Hilfe")
        case .interpreter:
            LioShowCardI18n.text(language, en: "Language help", zh: "语言协助", fr: "Aide linguistique", ja: "言葉のサポート", ru: "Языковая помощь", es: "Ayuda con el idioma", ko: "언어 도움", de: "Sprachhilfe")
        case .medical:
            LioShowCardI18n.text(language, en: "Medical help", zh: "就医求助", fr: "Aide médicale", ja: "医療の助け", ru: "Медицинская помощь", es: "Ayuda médica", ko: "의료 도움", de: "Medizinische Hilfe")
        case .police:
            LioShowCardI18n.text(language, en: "Police help", zh: "警方协助", fr: "Aide de la police", ja: "警察への相談", ru: "Помощь полиции", es: "Ayuda de la policía", ko: "경찰 도움", de: "Polizeihilfe")
        }
    }

    var content: LioShowCardContent {
        switch self {
        case .assistance:
            LioShowCardContent(mainZH: "我需要帮助，可以帮我一下吗？", english: ["I need help. Could you assist me, please?"])
        case .interpreter:
            LioShowCardContent(mainZH: "我不会说中文，可以帮我找一位会说英语的人吗？",
                               english: ["I don't speak Chinese. Could you help me find someone who speaks English?"])
        case .medical:
            LioShowCardContent(mainZH: "我需要看医生，可以告诉我该去哪里吗？",
                               english: ["I need to see a doctor. Could you show me where to go?"])
        case .police:
            LioShowCardContent(mainZH: "我需要帮助，可以帮我联系警方吗？",
                               english: ["I need help. Could you contact the police for me?"])
        }
    }

    /// Dual-track content: keeps `mainZH` and `english` intact while adding traveler-side `gloss` for `fr/ja/ru/es/ko/de`.
    func content(for language: LioLanguage) -> LioShowCardContent {
        var card = content
        switch language {
        case .english, .chinese:
            return card
        case .french, .japanese, .russian, .spanish, .korean, .german:
            let line: String = switch self {
            case .assistance:
                LioShowCardI18n.text(
                    language,
                    en: "I need help. Could you assist me, please?",
                    zh: "我需要帮助，可以帮我一下吗？",
                    fr: "J'ai besoin d'aide. Pouvez-vous m'aider, s'il vous plaît ?",
                    ja: "助けが必要です。手伝っていただけますか？",
                    ru: "Мне нужна помощь. Не могли бы вы мне помочь?",
                    es: "Necesito ayuda. ¿Podría ayudarme, por favor?",
                    ko: "도움이 필요해요. 도와주실 수 있나요?",
                    de: "Ich brauche Hilfe. Könnten Sie mir bitte helfen?"
                )
            case .interpreter:
                LioShowCardI18n.text(
                    language,
                    en: "I don't speak Chinese. Could you help me find someone who speaks English?",
                    zh: "我不会说中文，可以帮我找一位会说英语的人吗？",
                    fr: "Je ne parle pas chinois. Pouvez-vous m'aider à trouver quelqu'un qui parle anglais ?",
                    ja: "中国語が話せません。英語を話せる方を探していただけますか？",
                    ru: "Я не говорю по-китайски. Помогите, пожалуйста, найти кого-нибудь, кто говорит по-английски.",
                    es: "No hablo chino. ¿Podría ayudarme a encontrar a alguien que hable inglés?",
                    ko: "중국어를 못 해요. 영어를 할 수 있는 분을 찾아주실 수 있나요?",
                    de: "Ich spreche kein Chinesisch. Könnten Sie mir helfen, jemanden zu finden, der Englisch spricht?"
                )
            case .medical:
                LioShowCardI18n.text(
                    language,
                    en: "I need to see a doctor. Could you show me where to go?",
                    zh: "我需要看医生，可以告诉我该去哪里吗？",
                    fr: "J'ai besoin de voir un médecin. Pouvez-vous m'indiquer où aller ?",
                    ja: "医者に診てもらいたいです。どこへ行けばよいか教えていただけますか？",
                    ru: "Мне нужно к врачу. Подскажите, пожалуйста, куда обратиться.",
                    es: "Necesito ver a un médico. ¿Podría indicarme adónde ir?",
                    ko: "의사를 만나야 해요. 어디로 가야 하는지 알려주실 수 있나요?",
                    de: "Ich muss zum Arzt. Könnten Sie mir zeigen, wohin ich gehen soll?"
                )
            case .police:
                LioShowCardI18n.text(
                    language,
                    en: "I need help. Could you contact the police for me?",
                    zh: "我需要帮助，可以帮我联系警方吗？",
                    fr: "J'ai besoin d'aide. Pouvez-vous contacter la police pour moi ?",
                    ja: "助けが必要です。警察に連絡していただけますか？",
                    ru: "Мне нужна помощь. Не могли бы вы связаться с полицией?",
                    es: "Necesito ayuda. ¿Podría contactar a la policía por mí?",
                    ko: "도움이 필요해요. 경찰에 연락해 주실 수 있나요?",
                    de: "Ich brauche Hilfe. Könnten Sie bitte die Polizei für mich rufen?"
                )
            }
            card.gloss = [line]
            card.glossLanguage = language
            return card
        }
    }
}

/// The places a traveller shows a card in.
enum LioShowCardScene: String, CaseIterable, Identifiable, Sendable {
    case hotel, pharmacy, restaurant, payment, directions, bank

    var id: Self { self }

    var symbol: String {
        switch self {
        case .hotel: "bed.double"
        case .pharmacy: "cross.case"
        case .restaurant: "fork.knife"
        case .payment: "creditcard"
        case .directions: "signpost.right"
        case .bank: "banknote"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .hotel:
            LioShowCardI18n.text(language, en: "Hotel front desk", zh: "酒店前台", fr: "Réception de l'hôtel", ja: "ホテルのフロント", ru: "Стойка регистрации", es: "Recepción del hotel", ko: "호텔 프런트", de: "Hotelrezeption")
        case .pharmacy:
            LioShowCardI18n.text(language, en: "Pharmacy", zh: "药店", fr: "Pharmacie", ja: "薬局", ru: "Аптека", es: "Farmacia", ko: "약국", de: "Apotheke")
        case .restaurant:
            LioShowCardI18n.text(language, en: "Restaurant", zh: "餐厅", fr: "Restaurant", ja: "レストラン", ru: "Ресторан", es: "Restaurante", ko: "식당", de: "Restaurant")
        case .payment:
            LioShowCardI18n.text(language, en: "Paying", zh: "付款", fr: "Paiement", ja: "支払い", ru: "Оплата", es: "Pago", ko: "결제", de: "Bezahlen")
        case .directions:
            LioShowCardI18n.text(language, en: "Asking the way", zh: "问路", fr: "Demander son chemin", ja: "道を聞く", ru: "Как пройти", es: "Cómo llegar", ko: "길 묻기", de: "Nach dem Weg fragen")
        case .bank:
            LioShowCardI18n.text(language, en: "Bank and money exchange", zh: "银行与换汇", fr: "Banque et change", ja: "銀行・両替", ru: "Банк и обмен валют", es: "Banco y cambio", ko: "은행 및 환전", de: "Bank & Geldwechsel")
        }
    }

    var cards: [LioShowCardKind] {
        LioShowCardKind.allCases.filter { $0.scene == self }
    }
}

/// #2853 step 2: the cards lifted to the top of the page from the trip's travel info, each only for a kind of info the
/// traveller agreed to share (R-2a #2669). Diet consent covers halal, vegetarian and food allergies; a card for
/// getting around does not exist in the catalogue yet, so `mobility` lifts nothing today. Without consent nothing is
/// lifted and the page keeps its fixed order; withdrawing consent, or un-ticking the detail, takes the card away on
/// the next read. Private categories (659): the answer is computed on this phone and never leaves it.
enum LioShowCardPins {
    struct Consent: Equatable, Sendable {
        var diet = false
        var mobility = false
        /// Nothing agreed to.
        static let none = Consent()

        /// The page's answer until R-2a #2669 brings per-trip consent. With `G2CShowCardPinsEnabled` on, the diet
        /// kind is agreed to by what the traveller chose to keep on this phone: the "Remember" switch on the halal
        /// and vegetarian cards and the allergies kept with the cards; un-ticking or clearing withdraws it. The
        /// profile needs kept in the account are not read: their consent is for saving them only.
        static func onThisPhone(infoValue: Any?) -> Consent {
            Consent(diet: (infoValue as? String) == "YES")
        }

        static var current: Consent {
            onThisPhone(infoValue: Bundle.main.object(forInfoDictionaryKey: "G2CShowCardPinsEnabled"))
        }
    }

    /// The rows after a refresh. While an editor covers the list they stay as they are, also when the app comes back
    /// to the foreground: removing the row that pushed the editor would pop it.
    static func shown(_ current: [LioShowCardKind], listVisible: Bool, details: LioShowCardDetails,
                      consent: Consent) -> [LioShowCardKind] {
        listVisible ? pinned(details: details, consent: consent) : current
    }

    static func pinned(details: LioShowCardDetails, consent: Consent) -> [LioShowCardKind] {
        var cards: [LioShowCardKind] = []
        if consent.diet {
            let diets = Set(details.diet ?? [])
            if diets.contains(LioDietaryNeed.halal.rawValue) { cards.append(.halal) }
            if diets.contains(LioDietaryNeed.vegetarian.rawValue) { cards.append(.vegetarian) }
            if !details.foodAllergies.isEmpty { cards.append(.foodAllergy) }
        }
        return cards
    }
}

/// One card. Declaration order is the order shown in each scene.
extension LioShowCardKind {
    /// Whether this card has anything to show with the details entered so far; false only for an allergy card with
    /// nothing chosen, which the page then does not offer full screen.
    func canShow(_ input: LioShowCardInput) -> Bool { content(input).hasFace }
}

enum LioShowCardKind: String, CaseIterable, Identifiable, Sendable {
    case checkIn, extendStay, luggage, callTaxi
    case symptoms, sameMedicine, drugAllergy
    case noChilli, foodAllergy, halal, vegetarian
    case payCash, payForeignCard, scanMyCode, paymentFailed
    case howToGet, nearest, lost
    case exchange, atmCard, foreignCardATM

    var id: Self { self }

    var scene: LioShowCardScene {
        switch self {
        case .checkIn, .extendStay, .luggage, .callTaxi: .hotel
        case .symptoms, .sameMedicine, .drugAllergy: .pharmacy
        case .noChilli, .foodAllergy, .halal, .vegetarian: .restaurant
        case .payCash, .payForeignCard, .scanMyCode, .paymentFailed: .payment
        case .howToGet, .nearest, .lost: .directions
        case .exchange, .atmCard, .foreignCardATM: .bank
        }
    }

    var identifier: String { "lio.show-card." + rawValue }

    /// #2853: the diet a halal or vegetarian card stands for; nil for every other card.
    var dietaryNeed: LioDietaryNeed? {
        switch self {
        case .halal: .halal
        case .vegetarian: .vegetarian
        default: nil
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .checkIn:
            LioShowCardI18n.text(language, en: "Check in", zh: "办理入住", fr: "Enregistrement", ja: "チェックイン", ru: "Заселение", es: "Registrarse", ko: "체크인", de: "Einchecken")
        case .extendStay:
            LioShowCardI18n.text(language, en: "Extend my stay", zh: "续住", fr: "Prolonger le séjour", ja: "延泊", ru: "Продлить проживание", es: "Ampliar la estancia", ko: "연박", de: "Aufenthalt verlängern")
        case .luggage:
            LioShowCardI18n.text(language, en: "Leave my luggage", zh: "寄存行李", fr: "Déposer mes bagages", ja: "荷物を預ける", ru: "Оставить багаж", es: "Guardar el equipaje", ko: "짐 보관", de: "Gepäck aufbewahren")
        case .callTaxi:
            LioShowCardI18n.text(language, en: "Call me a taxi", zh: "帮我叫出租车", fr: "Appeler un taxi", ja: "タクシーを呼ぶ", ru: "Вызвать такси", es: "Pedir un taxi", ko: "택시 호출", de: "Taxi rufen")
        case .symptoms:
            LioShowCardI18n.text(language, en: "My symptoms", zh: "我的症状", fr: "Mes symptômes", ja: "症状", ru: "Мои симптомы", es: "Mis síntomas", ko: "증상", de: "Meine Symptome")
        case .sameMedicine:
            LioShowCardI18n.text(language, en: "A medicine I use", zh: "找我常用的药", fr: "Un médicament habituel", ja: "普段使う薬", ru: "Лекарство, которое я принимаю", es: "Un medicamento que uso", ko: "평소 복용하는 약", de: "Mein übliches Medikament")
        case .drugAllergy:
            LioShowCardI18n.text(language, en: "Medicine allergies", zh: "药物过敏", fr: "Allergies médicamenteuses", ja: "薬のアレルギー", ru: "Аллергия на лекарства", es: "Alergias a medicamentos", ko: "약물 알레르기", de: "Medikamentenallergien")
        case .noChilli:
            LioShowCardI18n.text(language, en: "No chilli", zh: "不要辣", fr: "Sans piment", ja: "辛さなし", ru: "Без острого", es: "Sin picante", ko: "맵지 않게", de: "Nicht scharf")
        case .foodAllergy:
            LioShowCardI18n.text(language, en: "Food allergies", zh: "食物过敏", fr: "Allergies alimentaires", ja: "食物アレルギー", ru: "Пищевая аллергия", es: "Alergias alimentarias", ko: "음식 알레르기", de: "Lebensmittelallergien")
        case .halal:
            LioShowCardI18n.text(language, en: "Halal", zh: "清真", fr: "Halal", ja: "ハラール", ru: "Халяль", es: "Halal", ko: "할랄", de: "Halal")
        case .vegetarian:
            LioShowCardI18n.text(language, en: "Vegetarian", zh: "素食", fr: "Végétarien", ja: "ベジタリアン", ru: "Вегетарианское", es: "Vegetariano", ko: "채식", de: "Vegetarisch")
        case .payCash:
            LioShowCardI18n.text(language, en: "Can I pay cash?", zh: "可以付现金吗", fr: "Puis-je payer en espèces ?", ja: "現金で払えますか", ru: "Можно оплатить наличными?", es: "¿Puedo pagar en efectivo?", ko: "현금 결제 가능한가요?", de: "Kann ich bar zahlen?")
        case .payForeignCard:
            LioShowCardI18n.text(language, en: "Can I pay by card?", zh: "可以刷外国卡吗", fr: "Puis-je payer par carte ?", ja: "海外カードで払えますか", ru: "Можно оплатить иностранной картой?", es: "¿Puedo pagar con tarjeta?", ko: "해외 카드로 결제 가능한가요?", de: "Kann ich mit Karte zahlen?")
        case .scanMyCode:
            LioShowCardI18n.text(language, en: "Scan my payment code", zh: "扫我的付款码", fr: "Scanner mon code de paiement", ja: "決済コードをスキャン", ru: "Отсканируйте код оплаты", es: "Escanear mi código de pago", ko: "결제 코드 스캔", de: "Meinen Zahlungscode scannen")
        case .paymentFailed:
            LioShowCardI18n.text(language, en: "My payment failed", zh: "付款没成功", fr: "Mon paiement a échoué", ja: "支払いが失敗しました", ru: "Платёж не прошёл", es: "Mi pago falló", ko: "결제 실패", de: "Zahlung fehlgeschlagen")
        case .howToGet:
            LioShowCardI18n.text(language, en: "How do I get there?", zh: "去这里怎么走", fr: "Comment y aller ?", ja: "ここへの行き方", ru: "Как туда добраться?", es: "¿Cómo llego allí?", ko: "가는 길 묻기", de: "Wie komme ich dorthin?")
        case .nearest:
            LioShowCardI18n.text(language, en: "Where is the nearest…", zh: "最近的……在哪", fr: "Où est le plus proche…", ja: "最寄りの…はどこ", ru: "Где ближайший…", es: "¿Dónde está el más cercano…?", ko: "가장 가까운 곳은 어디", de: "Wo ist in der Nähe…")
        case .lost:
            LioShowCardI18n.text(language, en: "I'm lost", zh: "我迷路了", fr: "Je suis perdu", ja: "道に迷いました", ru: "Я заблудился", es: "Estoy perdido", ko: "길을 잃었어요", de: "Ich habe mich verlaufen")
        case .exchange:
            LioShowCardI18n.text(language, en: "Exchange money", zh: "换人民币", fr: "Changer de l'argent", ja: "両替", ru: "Обменять деньги", es: "Cambiar dinero", ko: "환전", de: "Geld wechseln")
        case .atmCard:
            LioShowCardI18n.text(language, en: "ATM kept my card", zh: "ATM 吞卡", fr: "Le distributeur a avalé ma carte", ja: "ATMにカードが吸い込まれた", ru: "Банкомат забрал карту", es: "El cajero retuvo mi tarjeta", ko: "ATM에 카드가 삼켜짐", de: "Automat hat Karte eingezogen")
        case .foreignCardATM:
            LioShowCardI18n.text(language, en: "Foreign cards at the ATM", zh: "ATM 能否用外国卡", fr: "Cartes étrangères au distributeur", ja: "ATMで海外カード利用", ru: "Иностранные карты в банкомате", es: "Tarjetas extranjeras en cajero", ko: "ATM 해외 카드 사용", de: "Ausländische Karten am Automaten")
        }
    }

    /// Which details the card can carry; the card reads well without any of them.
    var fields: [LioShowCardField] {
        switch self {
        case .checkIn: [.bookingName]
        case .extendStay: [.nights, .roomNumber]
        case .luggage: [.roomNumber, .pickUpTime]
        case .callTaxi: [.destination]
        case .symptoms: [.symptoms, .symptomDays, .conditions]
        case .sameMedicine: [.medicineName, .conditions]
        case .drugAllergy: [.drugAllergies]
        case .noChilli: [.spice]
        case .foodAllergy: [.foodAllergies]
        case .halal, .vegetarian: [.rememberDiet]
        case .payCash, .payForeignCard, .paymentFailed: []
        case .scanMyCode: [.wallet]
        case .howToGet: [.place]
        case .nearest: [.nearest]
        case .lost: [.hotel]
        case .exchange: [.amount, .currency]
        case .atmCard: [.atmLocation]
        case .foreignCardATM: []
        }
    }

    func content(_ input: LioShowCardInput) -> LioShowCardContent {
        var card = cardContent(input)
        if scene == .hotel { card.presentation = .frontDesk }
        return card
    }

    /// Dual-track content for traveler preview/sheet: Chinese fields remain untouched while `gloss` carries
    /// the traveler's language (I18N-03: unreviewed medical/allergy disclaimers fall back to reviewed `en` unless opted in).
    func content(
        _ input: LioShowCardInput,
        language: LioLanguage,
        allowUnreviewedMedicalCopy: Bool = false
    ) -> LioShowCardContent {
        switch language {
        case .english, .chinese:
            return content(input)
        case .french, .japanese, .russian, .spanish, .korean, .german:
            if self == .foodAllergy {
                return LioAllergyStaffCard.content(
                    input.foodAllergies,
                    language: language,
                    allowUnreviewed: allowUnreviewedMedicalCopy
                ) ?? .noFace
            }
            var card = content(input)
            card.gloss = localizedGloss(input, language: language)
            card.glossLanguage = language
            if scene == .pharmacy {
                if allowUnreviewedMedicalCopy {
                    card.noteLocalized = LioShowCardContent.pharmacyNote(for: language, allowUnreviewed: true)
                } else {
                    card.noteLocalized = nil
                }
            }
            return card
        }
    }

    // swiftlint:disable:next cyclomatic_complexity function_body_length
    private func localizedGloss(_ input: LioShowCardInput, language: LioLanguage) -> [String] {
        switch self {
        case .checkIn:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, I have a reservation and would like to check in.",
                zh: "您好，我有预订，想办理入住。",
                fr: "Bonjour, j'ai une réservation et je souhaite m'enregistrer.",
                ja: "こんにちは。予約があるのでチェックインしたいです。",
                ru: "Здравствуйте, у меня бронь, хочу заселиться.",
                es: "Hola, tengo una reserva y quisiera registrarme.",
                ko: "안녕하세요, 예약이 있어 체크인하고 싶어요.",
                de: "Hallo, ich habe eine Reservierung und möchte einchecken."
            )]
            if let name = input.cleanBookingName {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "Reservation name: \(name)",
                    zh: "预订姓名：\(name)",
                    fr: "Nom de la réservation : \(name)",
                    ja: "予約名：\(name)",
                    ru: "Имя бронирования: \(name)",
                    es: "Nombre de la reserva: \(name)",
                    ko: "예약자 이름: \(name)",
                    de: "Name der Reservierung: \(name)"
                ))
            }
            lines.append(LioShowCardI18n.text(
                language,
                en: "Here is my passport.",
                zh: "这是我的护照。",
                fr: "Voici mon passeport.",
                ja: "パスポートはこちらです。",
                ru: "Вот мой паспорт.",
                es: "Aquí tiene mi pasaporte.",
                ko: "여권 여기 있어요.",
                de: "Hier ist mein Reisepass."
            ))
            return lines
        case .extendStay:
            let nights = max(1, min(input.nights, 30))
            let nText = LioLocalizedFormat.integer(nights, language: language)
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, I'd like to extend my stay by \(nights) \(nights == 1 ? "night" : "nights").",
                zh: "您好，我想续住 \(nights) 晚。",
                fr: "Bonjour, je souhaite prolonger mon séjour de \(nText) \(nights <= 1 ? "nuit" : "nuits").",
                ja: "こんにちは。\(nText)泊延泊したいです。",
                ru: "Здравствуйте, хочу продлить проживание на \(nText) \(LioPluralCategory.integer(nights, for: .russian) == .one ? "ночь" : (LioPluralCategory.integer(nights, for: .russian) == .few ? "ночи" : "ночей")).",
                es: "Hola, quisiera ampliar mi estancia \(nText) \(nights == 1 ? "noche" : "noches").",
                ko: "안녕하세요, \(nText)박 연박하고 싶어요.",
                de: "Hallo, ich möchte meinen Aufenthalt um \(nText) \(nights == 1 ? "Nacht" : "Nächte") verlängern."
            )]
            if let room = input.cleanRoomNumber {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "Room number: \(room)",
                    zh: "房间号：\(room)",
                    fr: "Numéro de chambre : \(room)",
                    ja: "部屋番号：\(room)",
                    ru: "Номер комнаты: \(room)",
                    es: "Número de habitación: \(room)",
                    ko: "객실 번호: \(room)",
                    de: "Zimmernummer: \(room)"
                ))
            }
            lines.append(LioShowCardI18n.text(
                language,
                en: "Is that possible?",
                zh: "请问可以吗？",
                fr: "Est-ce possible ?",
                ja: "可能でしょうか？",
                ru: "Это возможно?",
                es: "¿Es posible?",
                ko: "가능할까요?",
                de: "Ist das möglich?"
            ))
            return lines
        case .luggage:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, may I leave my luggage here?",
                zh: "您好，我想寄存行李，可以吗？",
                fr: "Bonjour, puis-je laisser mes bagages ici ?",
                ja: "こんにちは。荷物を預かっていただけますか？",
                ru: "Здравствуйте, можно оставить багаж здесь?",
                es: "Hola, ¿puedo dejar mi equipaje aquí?",
                ko: "안녕하세요, 짐을 맡겨도 될까요?",
                de: "Hallo, darf ich mein Gepäck hier abgeben?"
            )]
            if let room = input.cleanRoomNumber {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "Room number: \(room)",
                    zh: "房间号：\(room)",
                    fr: "Numéro de chambre : \(room)",
                    ja: "部屋番号：\(room)",
                    ru: "Номер комнаты: \(room)",
                    es: "Número de habitación: \(room)",
                    ko: "객실 번호: \(room)",
                    de: "Zimmernummer: \(room)"
                ))
            }
            if let time = input.cleanPickUpTime {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "I'll come back for it at about \(time).",
                    zh: "我大约 \(time) 回来取。",
                    fr: "Je reviendrai les chercher vers \(time).",
                    ja: "\(time)頃に受け取りに戻ります。",
                    ru: "Я заберу его примерно в \(time).",
                    es: "Volveré a recogerlo sobre las \(time).",
                    ko: "\(time)쯤 찾으러 올게요.",
                    de: "Ich hole es gegen \(time) Uhr wieder ab."
                ))
            }
            return lines
        case .callTaxi:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, could you call a taxi for me, please?",
                zh: "您好，可以帮我叫一辆出租车吗？",
                fr: "Bonjour, pouvez-vous m'appeler un taxi, s'il vous plaît ?",
                ja: "こんにちは。タクシーを呼んでいただけますか？",
                ru: "Здравствуйте, не могли бы вы вызвать мне такси?",
                es: "Hola, ¿podría pedirme un taxi, por favor?",
                ko: "안녕하세요, 택시를 불러주실 수 있나요?",
                de: "Hallo, könnten Sie bitte ein Taxi für mich rufen?"
            )]
            if let destination = input.cleanDestination {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "Destination: \(destination)",
                    zh: "目的地：\(destination)",
                    fr: "Destination : \(destination)",
                    ja: "目的地：\(destination)",
                    ru: "Пункт назначения: \(destination)",
                    es: "Destino: \(destination)",
                    ko: "목적지: \(destination)",
                    de: "Ziel: \(destination)"
                ))
            }
            return lines
        case .symptoms:
            let symptoms = LioSymptom.allCases.filter(input.symptoms.contains)
            var lines = [symptoms.isEmpty
                ? LioShowCardI18n.text(
                    language,
                    en: "Hello, I'm not feeling well.",
                    zh: "您好，我身体不太舒服。",
                    fr: "Bonjour, je ne me sens pas bien.",
                    ja: "こんにちは。体調があまりよくありません。",
                    ru: "Здравствуйте, я плохо себя чувствую.",
                    es: "Hola, no me encuentro bien.",
                    ko: "안녕하세요, 몸이 좀 안 좋아요.",
                    de: "Hallo, ich fühle mich nicht wohl."
                )
                : LioShowCardI18n.text(
                    language,
                    en: "Hello, I have these symptoms:",
                    zh: "您好，我有以下症状：",
                    fr: "Bonjour, j'ai les symptômes suivants :",
                    ja: "こんにちは。以下の症状があります：",
                    ru: "Здравствуйте, у меня следующие симптомы:",
                    es: "Hola, tengo estos síntomas:",
                    ko: "안녕하세요, 다음 증상이 있어요:",
                    de: "Hallo, ich habe diese Symptome:"
                )]
            lines += symptoms.map { $0.title(language) }
            if let days = input.symptomDays { lines.append(days.title(language)) }
            lines += localizedConditions(input, language: language)
            lines.append(LioShowCardI18n.text(
                language,
                en: "Is there an over-the-counter product that might help?",
                zh: "请问有适合的非处方药吗？",
                fr: "Avez-vous un médicament sans ordonnance qui pourrait aider ?",
                ja: "市販薬で合いそうなものはありますか？",
                ru: "Есть ли безрецептурное средство, которое может помочь?",
                es: "¿Hay algún medicamento sin receta que pueda ayudar?",
                ko: "도움이 될 만한 일반 의약품이 있을까요?",
                de: "Gibt es ein rezeptfreies Mittel, das helfen könnte?"
            ))
            return lines
        case .sameMedicine:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, this is a medicine I normally use. Do you have one with the same active ingredient?",
                zh: "您好，这是我平时用的药。请问有相同成分的吗？",
                fr: "Bonjour, voici un médicament que j'utilise habituellement. Avez-vous un équivalent avec le même principe actif ?",
                ja: "こんにちは。普段使っている薬です。同じ成分のものはありますか？",
                ru: "Здравствуйте, это лекарство, которое я обычно принимаю. Есть ли аналог с тем же действующим веществом?",
                es: "Hola, este es un medicamento que uso normalmente. ¿Tiene uno con el mismo principio activo?",
                ko: "안녕하세요, 평소 먹는 약이에요. 같은 성분의 약이 있을까요?",
                de: "Hallo, dieses Medikament nehme ich normalerweise. Haben Sie eines mit demselben Wirkstoff?"
            )]
            if let name = input.cleanMedicineName {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "Name or ingredient: \(name)",
                    zh: "药名或成分：\(name)",
                    fr: "Nom ou ingrédient : \(name)",
                    ja: "薬名または成分：\(name)",
                    ru: "Название или вещество: \(name)",
                    es: "Nombre o ingrediente: \(name)",
                    ko: "약 이름 또는 성분: \(name)",
                    de: "Name oder Wirkstoff: \(name)"
                ))
            }
            lines += localizedConditions(input, language: language)
            return lines
        case .drugAllergy:
            let allergies = LioDrugAllergen.allCases.filter(input.drugAllergies.contains)
            guard !allergies.isEmpty else {
                return [
                    LioShowCardI18n.text(
                        language,
                        en: "I'm allergic to some medicines.",
                        zh: "我对某些药物过敏。",
                        fr: "Je suis allergique à certains médicaments.",
                        ja: "いくつかの薬にアレルギーがあります。",
                        ru: "У меня аллергия на некоторые лекарства.",
                        es: "Soy alérgico a algunos medicamentos.",
                        ko: "일부 약물에 알레르기가 있어요.",
                        de: "Ich bin gegen einige Medikamente allergisch."
                    ),
                    LioShowCardI18n.text(
                        language,
                        en: "Please check the ingredients with me before giving me any medicine.",
                        zh: "给我药之前，请先跟我确认成分。",
                        fr: "Veuillez vérifier les ingrédients avec moi avant de me donner un médicament.",
                        ja: "薬を出す前に、成分を一緒に確認してください。",
                        ru: "Пожалуйста, проверьте состав со мной, прежде чем давать лекарство.",
                        es: "Por favor, revise los ingredientes conmigo antes de darme cualquier medicamento.",
                        ko: "약을 주시기 전에 성분을 먼저 확인해 주세요.",
                        de: "Bitte prüfen Sie die Inhaltsstoffe mit mir, bevor Sie mir ein Medikament geben."
                    ),
                ]
            }
            return [LioShowCardI18n.text(
                language,
                en: "I'm allergic to these medicines. Please help me avoid them:",
                zh: "我对以下药物过敏，请帮我避开：",
                fr: "Je suis allergique à ces médicaments. Merci de m'aider à les éviter :",
                ja: "以下の薬にアレルギーがあります。避けてください：",
                ru: "У меня аллергия на эти лекарства. Помогите их избежать:",
                es: "Soy alérgico a estos medicamentos. Ayúdeme a evitarlos:",
                ko: "다음 약물에 알레르기가 있어요. 피해 주세요:",
                de: "Ich bin gegen diese Medikamente allergisch. Bitte helfen Sie mir, sie zu vermeiden:"
            )] + allergies.map { $0.title(language) }
        case .noChilli:
            switch input.spice {
            case .none:
                return [LioShowCardI18n.text(
                    language,
                    en: "No chilli at all, please. Thank you!",
                    zh: "请不要放辣椒，一点辣都不要。谢谢！",
                    fr: "Sans piment du tout, s'il vous plaît. Merci !",
                    ja: "唐辛子は一切入れないでください。ありがとうございます。",
                    ru: "Пожалуйста, совсем без острого. Спасибо!",
                    es: "Sin picante en absoluto, por favor. ¡Gracias!",
                    ko: "매운 양념은 전혀 넣지 말아 주세요. 감사합니다!",
                    de: "Bitte ganz ohne Chili, gar nicht scharf. Vielen Dank!"
                )]
            case .mild:
                return [LioShowCardI18n.text(
                    language,
                    en: "Only a little chilli, please. Thank you!",
                    zh: "请少放辣椒，只要一点点辣。谢谢！",
                    fr: "Très peu de piment, s'il vous plaît. Merci !",
                    ja: "辛さはごく控えめにしてください。ありがとうございます。",
                    ru: "Пожалуйста, совсем чуть-чуть острого. Спасибо!",
                    es: "Solo un poco de picante, por favor. ¡Gracias!",
                    ko: "조금만 맵게 해 주세요. 감사합니다!",
                    de: "Bitte nur wenig Chili, leicht scharf. Vielen Dank!"
                )]
            }
        case .halal:
            return [LioShowCardI18n.text(
                language,
                en: "I only eat halal food: no pork, lard or alcohol, please. Thank you!",
                zh: "我只吃清真食品，请不要放猪肉和酒，也请不要用猪油。谢谢！",
                fr: "Je mange uniquement halal : sans porc, sans saindoux ni alcool, s'il vous plaît. Merci !",
                ja: "ハラールのみ食べます。豚肉・ラード・アルコールは入れないでください。ありがとうございます。",
                ru: "Я ем только халяль: без свинины, свиного жира и алкоголя. Спасибо!",
                es: "Solo como comida halal: sin cerdo, manteca ni alcohol, por favor. ¡Gracias!",
                ko: "할랄 음식만 먹어요. 돼지고기, 라드, 술을 넣지 말아 주세요. 감사합니다!",
                de: "Ich esse nur Halal: bitte kein Schweinefleisch, kein Schmalz und keinen Alkohol. Vielen Dank!"
            )]
        case .vegetarian:
            return [LioShowCardI18n.text(
                language,
                en: "I'm vegetarian: no meat, fish, seafood, meat broth or lard, please. Thank you!",
                zh: "我吃素，请不要放肉、鱼和海鲜，也不要用肉汤和猪油。谢谢！",
                fr: "Je suis végétarien : sans viande, poisson, fruits de mer, bouillon de viande ni saindoux. Merci !",
                ja: "ベジタリアンです。肉・魚・魚介類・肉だし・ラードは使わないでください。ありがとうございます。",
                ru: "Я вегетарианец: без мяса, рыбы, морепродуктов, мясного бульона и свиного жира. Спасибо!",
                es: "Soy vegetariano: sin carne, pescado, mariscos, caldo de carne ni manteca. ¡Gracias!",
                ko: "채식주의자예요. 고기, 생선, 해산물, 육수, 라드는 빼 주세요. 감사합니다!",
                de: "Ich esse vegetarisch: bitte kein Fleisch, keinen Fisch, keine Meeresfrüchte, keine Fleischbrühe und kein Schmalz. Vielen Dank!"
            )]
        case .foodAllergy:
            return []
        case .payCash:
            return [LioShowCardI18n.text(
                language,
                en: "Hello, can I pay in cash?",
                zh: "您好，请问可以付现金吗？",
                fr: "Bonjour, puis-je payer en espèces ?",
                ja: "こんにちは。現金で支払えますか？",
                ru: "Здравствуйте, можно оплатить наличными?",
                es: "Hola, ¿puedo pagar en efectivo?",
                ko: "안녕하세요, 현금으로 결제할 수 있나요?",
                de: "Hallo, kann ich bar bezahlen?"
            )]
        case .payForeignCard:
            return [
                LioShowCardI18n.text(
                    language,
                    en: "Hello, can I pay with a foreign bank card?",
                    zh: "您好，请问可以刷外国银行卡吗？",
                    fr: "Bonjour, puis-je payer avec une carte bancaire étrangère ?",
                    ja: "こんにちは。海外のカードで支払えますか？",
                    ru: "Здравствуйте, можно оплатить иностранной банковской картой?",
                    es: "Hola, ¿puedo pagar con una tarjeta bancaria extranjera?",
                    ko: "안녕하세요, 해외 카드로 결제할 수 있나요?",
                    de: "Hallo, kann ich mit einer ausländischen Bankkarte bezahlen?"
                ),
                LioShowCardI18n.text(
                    language,
                    en: "For example Visa or Mastercard.",
                    zh: "比如 Visa 或 Mastercard。",
                    fr: "Par exemple Visa ou Mastercard.",
                    ja: "例：Visa や Mastercard。",
                    ru: "Например, Visa или Mastercard.",
                    es: "Por ejemplo, Visa o Mastercard.",
                    ko: "예: Visa 또는 Mastercard.",
                    de: "Zum Beispiel Visa oder Mastercard."
                ),
            ]
        case .scanMyCode:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, could you scan my payment code, please?",
                zh: "您好，请帮我扫一下我的付款码。",
                fr: "Bonjour, pouvez-vous scanner mon code de paiement ?",
                ja: "こんにちは。支払いコードをスキャンしてください。",
                ru: "Здравствуйте, отсканируйте, пожалуйста, мой код оплаты.",
                es: "Hola, ¿podría escanear mi código de pago?",
                ko: "안녕하세요, 결제 코드를 스캔해 주시겠어요?",
                de: "Hallo, könnten Sie bitte meinen Zahlungscode scannen?"
            )]
            if let wallet = input.wallet {
                let w = wallet.title(language)
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "I'm using \(w).",
                    zh: "我用的是\(w)。",
                    fr: "J'utilise \(w).",
                    ja: "\(w)を使っています。",
                    ru: "Я использую \(w).",
                    es: "Estoy usando \(w).",
                    ko: "\(w)를 사용해요.",
                    de: "Ich nutze \(w)."
                ))
            }
            return lines
        case .paymentFailed:
            return [
                LioShowCardI18n.text(
                    language,
                    en: "Sorry, my payment didn't go through.",
                    zh: "不好意思，我的付款没有成功。",
                    fr: "Désolé, mon paiement n'a pas abouti.",
                    ja: "すみません、支払いがうまくいきませんでした。",
                    ru: "Извините, мой платёж не прошёл.",
                    es: "Disculpe, mi pago no se realizó.",
                    ko: "죄송해요, 결제가 완료되지 않았어요.",
                    de: "Entschuldigung, meine Zahlung hat nicht geklappt."
                ),
                LioShowCardI18n.text(
                    language,
                    en: "Could you first check whether you received it, so I don't pay twice?",
                    zh: "请先帮我看一下您那边有没有收到款，以免重复付款。",
                    fr: "Pouvez-vous d'abord vérifier si vous l'avez reçu pour éviter un double paiement ?",
                    ja: "二重払いにならないよう、先に着金を確認していただけますか？",
                    ru: "Проверьте, пожалуйста, поступил ли платёж, чтобы я не заплатил дважды.",
                    es: "¿Puede comprobar primero si lo recibió para no pagar dos veces?",
                    ko: "중복 결제가 되지 않도록 입금 여부를 먼저 확인해 주실 수 있나요?",
                    de: "Könnten Sie zuerst prüfen, ob die Zahlung eingegangen ist, damit ich nicht doppelt zahle?"
                ),
                LioShowCardI18n.text(
                    language,
                    en: "Could I pay another way? For example cash, a card, or you scan my payment code.",
                    zh: "可以换一种方式付吗？比如现金、刷卡，或者您扫我的付款码。",
                    fr: "Puis-je payer autrement ? Par exemple en espèces, par carte ou en scannant mon code.",
                    ja: "別の方法（現金・カード・コードスキャン）で払えますか？",
                    ru: "Можно оплатить иначе? Например, наличными, картой или по моему коду.",
                    es: "¿Puedo pagar de otra forma? Por ejemplo, en efectivo, tarjeta o escaneando mi código.",
                    ko: "현금, 카드, 결제 코드 스캔 등 다른 방법으로 결제할 수 있을까요?",
                    de: "Kann ich anders bezahlen? Zum Beispiel bar, mit Karte oder indem Sie meinen Zahlungscode scannen."
                ),
            ]
        case .howToGet:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, how do I get here?",
                zh: "您好，请问去这里怎么走？",
                fr: "Bonjour, comment puis-je me rendre ici ?",
                ja: "こんにちは。ここへはどう行けばよいですか？",
                ru: "Здравствуйте, как добраться до этого места?",
                es: "Hola, ¿cómo puedo llegar aquí?",
                ko: "안녕하세요, 여기로 가려면 어떻게 가야 하나요?",
                de: "Hallo, wie komme ich dorthin?"
            )]
            if let place = input.cleanPlace { lines.append(place) }
            lines.append(LioShowCardI18n.text(
                language,
                en: "Could you show me on a map?",
                zh: "可以在地图上指给我看吗？",
                fr: "Pouvez-vous me montrer sur la carte ?",
                ja: "地図で指さして教えていただけますか？",
                ru: "Можете показать на карте?",
                es: "¿Podría indicármelo en el mapa?",
                ko: "지도에서 가리켜 주실 수 있나요?",
                de: "Könnten Sie es mir auf der Karte zeigen?"
            ))
            return lines
        case .nearest:
            let place = input.nearest.title(language)
            return [
                LioShowCardI18n.text(
                    language,
                    en: "Hello, where is the nearest \(place)?",
                    zh: "您好，请问最近的\(place)在哪里？",
                    fr: "Bonjour, où se trouve : \(place) (le plus proche) ?",
                    ja: "こんにちは。最寄りの\(place)はどこですか？",
                    ru: "Здравствуйте, где находится ближайший объект: \(place)?",
                    es: "Hola, ¿dónde está el lugar más cercano: \(place)?",
                    ko: "안녕하세요, 가장 가까운 \(place)이(가) 어디에 있나요?",
                    de: "Hallo, wo finde ich in der Nähe: \(place)?"
                ),
                LioShowCardI18n.text(
                    language,
                    en: "Could you point me in the right direction?",
                    zh: "可以给我指一下方向吗？",
                    fr: "Pouvez-vous m'indiquer la direction ?",
                    ja: "方向を教えていただけますか？",
                    ru: "Подскажите, пожалуйста, направление.",
                    es: "¿Podría indicarme la dirección?",
                    ko: "방향을 알려주실 수 있나요?",
                    de: "Könnten Sie mir die Richtung zeigen?"
                ),
            ]
        case .lost:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, I'm lost and need to get back to my hotel.",
                zh: "您好，我迷路了，想回我住的酒店。",
                fr: "Bonjour, je suis perdu et je dois retourner à mon hôtel.",
                ja: "こんにちは。道に迷いました。ホテルに戻りたいです。",
                ru: "Здравствуйте, я заблудился и хочу вернуться в отель.",
                es: "Hola, estoy perdido y necesito volver a mi hotel.",
                ko: "안녕하세요, 길을 잃었어요. 호텔로 돌아가고 싶어요.",
                de: "Hallo, ich habe mich verlaufen und muss zurück zu meinem Hotel."
            )]
            if input.hotel != nil {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "My hotel is shown above in Chinese.",
                    zh: "酒店地址见上方中文。",
                    fr: "Mon hôtel est indiqué ci-dessus en chinois.",
                    ja: "ホテルの情報は上の中国語に表示されています。",
                    ru: "Название и адрес отеля указаны выше на китайском.",
                    es: "Mi hotel aparece arriba en chino.",
                    ko: "호텔 정보가 위에 중국어로 표시되어 있어요.",
                    de: "Mein Hotel steht oben auf Chinesisch."
                ))
            }
            lines.append(LioShowCardI18n.text(
                language,
                en: "Could you tell me how to get there, or help me get a taxi?",
                zh: "可以告诉我怎么走，或者帮我叫一辆出租车吗？",
                fr: "Pouvez-vous m'indiquer le chemin ou m'aider à prendre un taxi ?",
                ja: "行き方を教えていただくか、タクシーを呼んでいただけますか？",
                ru: "Подскажите, как туда добраться, или помогите вызвать такси.",
                es: "¿Puede decirme cómo llegar o ayudarme a pedir un taxi?",
                ko: "가는 길을 알려주시거나 택시를 불러주실 수 있나요?",
                de: "Könnten Sie mir den Weg erklären oder mir helfen, ein Taxi zu bekommen?"
            ))
            return lines
        case .exchange:
            let c = input.currency.title(language)
            if let amount = input.cleanAmount {
                return [
                    LioShowCardI18n.text(
                        language,
                        en: "Hello, I'd like to exchange \(amount) \(input.currency.english(amount: amount)) for Chinese yuan.",
                        zh: "您好，我想把 \(amount) \(c)换成人民币。",
                        fr: "Bonjour, je souhaite changer \(amount) \(c) en yuans chinois.",
                        ja: "こんにちは。\(amount) \(c)を人民元に両替したいです。",
                        ru: "Здравствуйте, хочу обменять \(amount) \(c) на китайские юани.",
                        es: "Hola, quisiera cambiar \(amount) \(c) por yuanes chinos.",
                        ko: "안녕하세요, \(amount) \(c)를 위안화로 환전하고 싶어요.",
                        de: "Hallo, ich möchte \(amount) \(c) in chinesische Yuan wechseln."
                    ),
                    LioShowCardI18n.text(
                        language,
                        en: "Here is my passport.",
                        zh: "这是我的护照。",
                        fr: "Voici mon passeport.",
                        ja: "パスポートはこちらです。",
                        ru: "Вот мой паспорт.",
                        es: "Aquí tiene mi pasaporte.",
                        ko: "여권 여기 있어요.",
                        de: "Hier ist mein Reisepass."
                    ),
                ]
            }
            return [
                LioShowCardI18n.text(
                    language,
                    en: "Hello, I'd like to exchange \(c) for Chinese yuan.",
                    zh: "您好，我想把\(c)换成人民币。",
                    fr: "Bonjour, je souhaite changer des \(c) en yuans chinois.",
                    ja: "こんにちは。\(c)を人民元に両替したいです。",
                    ru: "Здравствуйте, хочу обменять \(c) на китайские юани.",
                    es: "Hola, quisiera cambiar \(c) por yuanes chinos.",
                    ko: "안녕하세요, \(c)를 위안화로 환전하고 싶어요.",
                    de: "Hallo, ich möchte \(c) in chinesische Yuan wechseln."
                ),
                LioShowCardI18n.text(
                    language,
                    en: "Here is my passport.",
                    zh: "这是我的护照。",
                    fr: "Voici mon passeport.",
                    ja: "パスポートはこちらです。",
                    ru: "Вот мой паспорт.",
                    es: "Aquí tiene mi pasaporte.",
                    ko: "여권 여기 있어요.",
                    de: "Hier ist mein Reisepass."
                ),
            ]
        case .atmCard:
            var lines = [LioShowCardI18n.text(
                language,
                en: "Hello, the ATM kept my bank card. Could you help me, please?",
                zh: "您好，ATM 把我的银行卡吞了，请帮我处理。",
                fr: "Bonjour, le distributeur a retenu ma carte bancaire. Pouvez-vous m'aider ?",
                ja: "こんにちは。ATMにカードが吸い込まれました。助けていただけますか？",
                ru: "Здравствуйте, банкомат забрал мою карту. Помогите, пожалуйста.",
                es: "Hola, el cajero automático retuvo mi tarjeta. ¿Puede ayudarme?",
                ko: "안녕하세요, ATM에서 카드가 나오지 않아요. 도와주실 수 있나요?",
                de: "Hallo, der Geldautomat hat meine Bankkarte eingezogen. Könnten Sie mir bitte helfen?"
            )]
            if let location = input.cleanATMLocation {
                lines.append(LioShowCardI18n.text(
                    language,
                    en: "ATM location: \(location)",
                    zh: "ATM 位置：\(location)",
                    fr: "Emplacement du distributeur : \(location)",
                    ja: "ATMの場所：\(location)",
                    ru: "Расположение банкомата: \(location)",
                    es: "Ubicación del cajero: \(location)",
                    ko: "ATM 위치: \(location)",
                    de: "Standort des Automaten: \(location)"
                ))
            }
            lines.append(LioShowCardI18n.text(
                language,
                en: "Here is my passport.",
                zh: "这是我的护照。",
                fr: "Voici mon passeport.",
                ja: "パスポートはこちらです。",
                ru: "Вот мой паспорт.",
                es: "Aquí tiene mi pasaporte.",
                ko: "여권 여기 있어요.",
                de: "Hier ist mein Reisepass."
            ))
            return lines
        case .foreignCardATM:
            return [
                LioShowCardI18n.text(
                    language,
                    en: "Hello, can I withdraw Chinese yuan with a foreign bank card at this ATM?",
                    zh: "您好，请问这里的 ATM 可以用外国银行卡取人民币吗？",
                    fr: "Bonjour, puis-je retirer des yuans chinois avec une carte étrangère à ce distributeur ?",
                    ja: "こんにちは。このATMで海外カードから人民元を引き出せますか？",
                    ru: "Здравствуйте, можно снять юани в этом банкомате с иностранной карты?",
                    es: "Hola, ¿puedo retirar yuanes con una tarjeta extranjera en este cajero?",
                    ko: "안녕하세요, 이 ATM에서 해외 카드로 위안화를 인출할 수 있나요?",
                    de: "Hallo, kann ich an diesem Automaten mit einer ausländischen Bankkarte Yuan abheben?"
                ),
                LioShowCardI18n.text(
                    language,
                    en: "My card is from a foreign bank (for example Visa or Mastercard).",
                    zh: "我的卡是外国银行卡（比如 Visa、Mastercard）。",
                    fr: "Ma carte est émise par une banque étrangère (ex. Visa ou Mastercard).",
                    ja: "海外発行のカードです（例：Visa、Mastercard）。",
                    ru: "Моя карта выпущена иностранным банком (например, Visa или Mastercard).",
                    es: "Mi tarjeta es de un banco extranjero (por ejemplo, Visa o Mastercard).",
                    ko: "해외 은행 카드예요(예: Visa, Mastercard).",
                    de: "Meine Karte ist von einer ausländischen Bank (z. B. Visa oder Mastercard)."
                ),
            ]
        }
    }

    private func localizedConditions(_ input: LioShowCardInput, language: LioLanguage) -> [String] {
        var lines: [String] = []
        for condition in LioPharmacyCondition.allCases where input.conditions.contains(condition) {
            switch condition {
            case .pregnant:
                lines.append(condition.title(language))
            case .breastfeeding:
                lines.append(condition.title(language))
            case .forChild:
                if let age = input.cleanChildAge {
                    lines.append(LioShowCardI18n.text(
                        language,
                        en: "This is for a child aged \(age).",
                        zh: "这是给孩子用的，孩子 \(age) 岁。",
                        fr: "C'est pour un enfant de \(age) ans.",
                        ja: "子ども用です（\(age)歳）。",
                        ru: "Это для ребёнка, возраст: \(age).",
                        es: "Es para un niño de \(age) años.",
                        ko: "어린이용이에요(\(age)세).",
                        de: "Dies ist für ein Kind (\(age) \(age == "1" ? "Jahr" : "Jahre"))."
                    ))
                } else {
                    lines.append(LioShowCardI18n.text(
                        language,
                        en: "This is for a child.",
                        zh: "这是给孩子用的。",
                        fr: "C'est pour un enfant.",
                        ja: "子ども用です。",
                        ru: "Это для ребёнка.",
                        es: "Es para un niño.",
                        ko: "어린이용이에요.",
                        de: "Dies ist für ein Kind."
                    ))
                }
            }
        }
        return lines
    }

    // swiftlint:disable:next cyclomatic_complexity function_body_length
    private func cardContent(_ input: LioShowCardInput) -> LioShowCardContent {
        switch self {
        case .checkIn:
            var card = LioShowCardContent(mainZH: "您好，我有预订，想办理入住。",
                                          english: ["Hello, I have a reservation and would like to check in."])
            if let name = input.cleanBookingName {
                card.detailsZH.append("预订姓名：" + name)
                card.english.append("Reservation name: " + name)
            }
            card.detailsZH.append("这是我的护照。")
            card.english.append("Here is my passport.")
            return card
        case .extendStay:
            let nights = max(1, min(input.nights, 30))
            var card = LioShowCardContent(mainZH: "您好，我想续住 \(nights) 晚。",
                                          english: ["Hello, I'd like to extend my stay by \(nights) \(nights == 1 ? "night" : "nights")."])
            if let room = input.cleanRoomNumber {
                card.detailsZH.append("房间号：" + room)
                card.english.append("Room number: " + room)
            }
            card.detailsZH.append("请问可以吗？")
            card.english.append("Is that possible?")
            return card
        case .luggage:
            var card = LioShowCardContent(mainZH: "您好，我想寄存行李，可以吗？",
                                          english: ["Hello, may I leave my luggage here?"])
            if let room = input.cleanRoomNumber {
                card.detailsZH.append("房间号：" + room)
                card.english.append("Room number: " + room)
            }
            if let time = input.cleanPickUpTime {
                card.detailsZH.append("我大约 \(time) 回来取。")
                card.english.append("I'll come back for it at about \(time).")
            }
            return card
        case .callTaxi:
            var card = LioShowCardContent(mainZH: "您好，可以帮我叫一辆出租车吗？",
                                          english: ["Hello, could you call a taxi for me, please?"])
            if let destination = input.cleanDestination {
                card.detailsZH.append("目的地：" + destination)
                card.english.append("Destination: " + destination)
            }
            return card
        case .symptoms:
            let symptoms = LioSymptom.allCases.filter(input.symptoms.contains)
            var card = symptoms.isEmpty
                ? LioShowCardContent(mainZH: "您好，我身体不太舒服。", english: ["Hello, I'm not feeling well."])
                : LioShowCardContent(mainZH: "您好，我有以下症状：", english: ["Hello, I have these symptoms:"])
            card.detailsZH += symptoms.map(\.chinese)
            card.english += symptoms.map(\.english)
            if let days = input.symptomDays {
                card.detailsZH.append(days.chinese)
                card.english.append(days.english)
            }
            card.addConditions(input)
            card.detailsZH.append("请问有适合的非处方药吗？")
            card.english.append("Is there an over-the-counter product that might help?")
            return card.withPharmacyNote()
        case .sameMedicine:
            var card = LioShowCardContent(mainZH: "您好，这是我平时用的药。请问有相同成分的吗？",
                                          english: ["Hello, this is a medicine I normally use. Do you have one with the same active ingredient?"])
            if let name = input.cleanMedicineName {
                card.detailsZH.append("药名或成分：" + name)
                card.english.append("Name or ingredient: " + name)
            }
            card.addConditions(input)
            return card.withPharmacyNote()
        case .drugAllergy:
            let allergies = LioDrugAllergen.allCases.filter(input.drugAllergies.contains)
            guard !allergies.isEmpty else {
                return LioShowCardContent(mainZH: "我对某些药物过敏。", detailsZH: ["给我药之前，请先跟我确认成分。"],
                                          english: ["I'm allergic to some medicines.",
                                                    "Please check the ingredients with me before giving me any medicine."])
                    .withPharmacyNote()
            }
            var card = LioShowCardContent(mainZH: "我对以下药物过敏，请帮我避开：",
                                          english: ["I'm allergic to these medicines. Please help me avoid them:"])
            card.detailsZH += allergies.map(\.chinese)
            card.english += allergies.map(\.english)
            return card.withPharmacyNote()
        case .noChilli:
            switch input.spice {
            case .none:
                return LioShowCardContent(mainZH: "请不要放辣椒，一点辣都不要。",
                                          detailsZH: ["谢谢！"], english: ["No chilli at all, please. Thank you!"])
            case .mild:
                return LioShowCardContent(mainZH: "请少放辣椒，只要一点点辣。",
                                          detailsZH: ["谢谢！"], english: ["Only a little chilli, please. Thank you!"])
            }
        case .halal, .vegetarian:
            // #2853: the sentence is the menu's own (`LioDietaryNeed`), so the card and the order card say the same.
            guard let need = dietaryNeed else { preconditionFailure("diet cards have a dietary need") }
            return LioShowCardContent(mainZH: need.staffSentenceZH, detailsZH: ["谢谢！"],
                                      english: [need.staffSentenceEN + " Thank you!"])
        case .foodAllergy:
            // The traveller's confirmed list in JT's sentence, and nothing else. With nothing chosen there is no card:
            // the page tells the traveller to choose, and the card cannot be shown.
            return LioAllergyStaffCard.content(input.foodAllergies) ?? .noFace
        case .payCash:
            return LioShowCardContent(mainZH: "您好，请问可以付现金吗？", english: ["Hello, can I pay in cash?"])
        case .payForeignCard:
            return LioShowCardContent(mainZH: "您好，请问可以刷外国银行卡吗？", detailsZH: ["比如 Visa 或 Mastercard。"],
                                      english: ["Hello, can I pay with a foreign bank card?", "For example Visa or Mastercard."])
        case .scanMyCode:
            var card = LioShowCardContent(mainZH: "您好，请帮我扫一下我的付款码。",
                                          english: ["Hello, could you scan my payment code, please?"])
            if let wallet = input.wallet {
                card.detailsZH.append("我用的是\(wallet.chinese)。")
                card.english.append("I'm using \(wallet.english).")
            }
            return card
        case .paymentFailed:
            return LioShowCardContent(mainZH: "不好意思，我的付款没有成功。",
                                      detailsZH: ["请先帮我看一下您那边有没有收到款，以免重复付款。",
                                                  "可以换一种方式付吗？比如现金、刷卡，或者您扫我的付款码。"],
                                      english: ["Sorry, my payment didn't go through.",
                                                "Could you first check whether you received it, so I don't pay twice?",
                                                "Could I pay another way? For example cash, a card, or you scan my payment code."])
        case .howToGet:
            var card = LioShowCardContent(mainZH: "您好，请问去这里怎么走？", english: ["Hello, how do I get here?"])
            if let place = input.cleanPlace {
                card.detailsZH.append(place)
                card.english.append(place)
            }
            card.detailsZH.append("可以在地图上指给我看吗？")
            card.english.append("Could you show me on a map?")
            return card
        case .nearest:
            let place = input.nearest
            return LioShowCardContent(mainZH: "您好，请问最近的\(place.chinese)在哪里？",
                                      detailsZH: ["可以给我指一下方向吗？"],
                                      english: ["Hello, where is the nearest \(place.english)?", "Could you point me in the right direction?"])
        case .lost:
            var card = LioShowCardContent(mainZH: "您好，我迷路了，想回我住的酒店。",
                                          english: ["Hello, I'm lost and need to get back to my hotel."])
            if let hotel = input.hotel {
                card.detailsZH.append(hotel.nameZH)
                if let address = hotel.addressZH?.nonEmpty { card.detailsZH.append(address) }
                card.english.append("My hotel is shown above in Chinese.")
            }
            card.detailsZH.append("可以告诉我怎么走，或者帮我叫一辆出租车吗？")
            card.english.append("Could you tell me how to get there, or help me get a taxi?")
            return card
        case .exchange:
            let currency = input.currency
            if let amount = input.cleanAmount {
                return LioShowCardContent(mainZH: "您好，我想把 \(amount) \(currency.chinese)换成人民币。",
                                          detailsZH: ["这是我的护照。"],
                                          english: ["Hello, I'd like to exchange \(amount) \(currency.english(amount: amount)) for Chinese yuan.", "Here is my passport."])
            }
            return LioShowCardContent(mainZH: "您好，我想把\(currency.chinese)换成人民币。",
                                      detailsZH: ["这是我的护照。"],
                                      english: ["Hello, I'd like to exchange \(currency.english) for Chinese yuan.", "Here is my passport."])
        case .atmCard:
            var card = LioShowCardContent(mainZH: "您好，ATM 把我的银行卡吞了，请帮我处理。",
                                          english: ["Hello, the ATM kept my bank card. Could you help me, please?"])
            if let location = input.cleanATMLocation {
                card.detailsZH.append("ATM 位置：" + location)
                card.english.append("ATM location: " + location)
            }
            card.detailsZH.append("这是我的护照。")
            card.english.append("Here is my passport.")
            return card
        case .foreignCardATM:
            return LioShowCardContent(mainZH: "您好，请问这里的 ATM 可以用外国银行卡取人民币吗？",
                                      detailsZH: ["我的卡是外国银行卡（比如 Visa、Mastercard）。"],
                                      english: ["Hello, can I withdraw Chinese yuan with a foreign bank card at this ATM?",
                                                "My card is from a foreign bank (for example Visa or Mastercard)."])
        }
    }
}

enum LioShowCardField: String, CaseIterable, Sendable {
    case bookingName, nights, roomNumber, pickUpTime, destination
    case symptoms, symptomDays, conditions, medicineName, drugAllergies
    case spice, foodAllergies, rememberDiet
    case wallet
    case place, nearest, hotel
    case amount, currency, atmLocation
}

private extension LioShowCardContent {
    /// Pregnancy, breastfeeding or a child's medicine: shown only when the traveller ticks them (JT, 2026-11-25).
    mutating func addConditions(_ input: LioShowCardInput) {
        for condition in LioPharmacyCondition.allCases where input.conditions.contains(condition) {
            switch condition {
            case .pregnant:
                detailsZH.append("我怀孕了。")
                english.append("I'm pregnant.")
            case .breastfeeding:
                detailsZH.append("我在哺乳期。")
                english.append("I'm breastfeeding.")
            case .forChild:
                if let age = input.cleanChildAge {
                    detailsZH.append("这是给孩子用的，孩子 \(age) 岁。")
                    english.append("This is for a child aged \(age).")
                } else {
                    detailsZH.append("这是给孩子用的。")
                    english.append("This is for a child.")
                }
            }
        }
    }

    func withPharmacyNote() -> Self {
        var card = self
        card.noteZH = "本卡只说明症状和需求，不是诊断。用药请遵医嘱、咨询药师。"
        card.noteEN = "This card only describes my symptoms and what I am looking for; it is not a diagnosis. Please follow your doctor's advice and ask the pharmacist."
        return card
    }
}

/// The traveller's own details for the cards. Kept on this device only.
struct LioShowCardInput: Equatable, Sendable {
    struct Hotel: Equatable, Sendable {
        let nameZH: String
        let addressZH: String?
    }

    static let maximumTextLength = 60

    var hotel: Hotel?
    var bookingName: String?
    var nights = 1
    var roomNumber: String?
    var pickUpTime: String?
    var destinationZH: String?
    var symptoms: Set<LioSymptom> = []
    var symptomDays: LioSymptomDays?
    var medicineName: String?
    var conditions: Set<LioPharmacyCondition> = []
    var childAge: String?
    var drugAllergies: Set<LioDrugAllergen> = []
    var spice = LioSpiceLevel.none
    var foodAllergies: Set<LioFoodAllergen> = []
    /// #2853: halal or vegetarian, ticked on its card or on the menu; stays on this phone (659).
    var diet: Set<LioDietaryNeed> = []
    var wallet: LioPaymentWallet?
    var placeZH: String?
    var nearest = LioNearestPlace.metro
    var amount: String?
    var currency = LioExchangeCurrency.usd
    var atmLocation: String?

    init(hotel: Hotel? = nil, nights: Int = 1, destinationZH: String? = nil) {
        self.hotel = hotel
        self.nights = nights
        self.destinationZH = destinationZH
    }

    var cleanBookingName: String? { Self.clean(bookingName) }
    var cleanRoomNumber: String? { Self.clean(roomNumber) }
    var cleanPickUpTime: String? { Self.clean(pickUpTime) }
    var cleanDestination: String? { Self.clean(destinationZH) }
    var cleanMedicineName: String? { Self.clean(medicineName) }
    var cleanPlace: String? { Self.clean(placeZH) }
    var cleanATMLocation: String? { Self.clean(atmLocation) }
    /// A child's age in whole years, 0–17.
    var cleanChildAge: String? {
        guard let value = Self.clean(childAge), value.count <= 2, value.allSatisfy({ $0.isASCII && $0.isNumber }),
              let years = Int(value), years < 18 else { return nil }
        return String(years)
    }

    /// Digits, a decimal point and thousands separators only.
    var cleanAmount: String? {
        guard let value = Self.clean(amount),
              value.allSatisfy({ $0.isASCII && ($0.isNumber || $0 == "." || $0 == ",") }),
              value.contains(where: \.isNumber) else { return nil }
        return value
    }

    static func clean(_ text: String?) -> String? {
        guard let trimmed = text?.trimmingCharacters(in: .whitespacesAndNewlines).nonEmpty else { return nil }
        return String(trimmed.prefix(maximumTextLength))
    }
}

/// Common symptoms a pharmacist can act on. Describes what the traveller feels, never what it is.
enum LioSymptom: String, CaseIterable, Identifiable, Sendable {
    case fever, headache, cough, soreThroat, runnyNose, diarrhoea, stomachAche, nausea, rash, insectBites, sunburn, smallCut
    var id: Self { self }
    var chinese: String {
        switch self {
        case .fever: "发烧"
        case .headache: "头痛"
        case .cough: "咳嗽"
        case .soreThroat: "喉咙痛"
        case .runnyNose: "流鼻涕、鼻塞"
        case .diarrhoea: "腹泻"
        case .stomachAche: "胃痛、肚子痛"
        case .nausea: "恶心、晕车"
        case .rash: "皮肤痒、起疹子"
        case .insectBites: "蚊虫叮咬"
        case .sunburn: "晒伤"
        case .smallCut: "小伤口、擦伤"
        }
    }
    var english: String {
        switch self {
        case .fever: "Fever"
        case .headache: "Headache"
        case .cough: "Cough"
        case .soreThroat: "Sore throat"
        case .runnyNose: "Runny or blocked nose"
        case .diarrhoea: "Diarrhoea"
        case .stomachAche: "Stomach ache"
        case .nausea: "Nausea or motion sickness"
        case .rash: "Itchy skin or a rash"
        case .insectBites: "Insect bites"
        case .sunburn: "Sunburn"
        case .smallCut: "A small cut or graze"
        }
    }
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .fever:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Fièvre", ja: "発熱", ru: "Температура", es: "Fiebre", ko: "발열", de: "Fieber")
        case .headache:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Mal de tête", ja: "頭痛", ru: "Головная боль", es: "Dolor de cabeza", ko: "두통", de: "Kopfschmerzen")
        case .cough:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Toux", ja: "咳", ru: "Кашель", es: "Tos", ko: "기침", de: "Husten")
        case .soreThroat:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Mal de gorge", ja: "のどの痛み", ru: "Боль в горле", es: "Dolor de garganta", ko: "인후통", de: "Halsschmerzen")
        case .runnyNose:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Nez qui coule ou bouché", ja: "鼻水・鼻づまり", ru: "Насморк или заложенность", es: "Congestión o secreción nasal", ko: "콧물·코막힘", de: "Schnupfen oder verstopfte Nase")
        case .diarrhoea:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Diarrhée", ja: "下痢", ru: "Диарея", es: "Diarrea", ko: "설사", de: "Durchfall")
        case .stomachAche:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Maux d'estomac", ja: "腹痛・胃痛", ru: "Боль в животе", es: "Dolor de estómago", ko: "복통·위통", de: "Bauchschmerzen")
        case .nausea:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Nausées ou mal des transports", ja: "吐き気・乗り物酔い", ru: "Тошнота или укачивание", es: "Náuseas o mareo", ko: "메스꺼움·멀미", de: "Übelkeit oder Reisekrankheit")
        case .rash:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Démangeaisons ou éruption", ja: "かゆみ・発疹", ru: "Зуд или сыпь", es: "Picor o sarpullido", ko: "가려움·발진", de: "Juckreiz oder Hautausschlag")
        case .insectBites:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Piqûres d'insectes", ja: "虫刺され", ru: "Укусы насекомых", es: "Picaduras de insectos", ko: "벌레 물림", de: "Insektenstiche")
        case .sunburn:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Coup de soleil", ja: "日焼け", ru: "Солнечный ожог", es: "Quemadura solar", ko: "햇빛 화상", de: "Sonnenbrand")
        case .smallCut:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Petite coupure ou éraflure", ja: "小さな切り傷・すり傷", ru: "Небольшой порез или ссадина", es: "Corte o raspadura leve", ko: "작은 상처·찰과상", de: "Kleiner Schnitt oder Schürfwunde")
        }
    }
}

enum LioSymptomDays: String, CaseIterable, Identifiable, Sendable {
    case today, twoToThree, moreThanThree
    var id: Self { self }
    var chinese: String {
        switch self {
        case .today: "今天开始的"
        case .twoToThree: "已经 2–3 天"
        case .moreThanThree: "已经 3 天以上"
        }
    }
    var english: String {
        switch self {
        case .today: "Started today"
        case .twoToThree: "For 2–3 days"
        case .moreThanThree: "For more than 3 days"
        }
    }
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .today:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Commencé aujourd'hui", ja: "今日から", ru: "Началось сегодня", es: "Empezó hoy", ko: "오늘 시작됨", de: "Seit heute")
        case .twoToThree:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Depuis 2 à 3 jours", ja: "2〜3日間", ru: "2–3 дня", es: "Desde hace 2–3 días", ko: "2~3일째", de: "Seit 2–3 Tagen")
        case .moreThanThree:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Depuis plus de 3 jours", ja: "3日以上", ru: "Более 3 дней", es: "Más de 3 días", ko: "3일 이상", de: "Seit mehr als 3 Tagen")
        }
    }
}

enum LioPharmacyCondition: String, CaseIterable, Codable, Identifiable, Sendable {
    case pregnant, breastfeeding, forChild
    var id: Self { self }
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .pregnant:
            LioShowCardI18n.text(language, en: "I'm pregnant", zh: "我怀孕了", fr: "Je suis enceinte", ja: "妊娠中です", ru: "Я беременна", es: "Estoy embarazada", ko: "임신 중이에요", de: "Ich bin schwanger")
        case .breastfeeding:
            LioShowCardI18n.text(language, en: "I'm breastfeeding", zh: "我在哺乳期", fr: "J'allaite", ja: "授乳中です", ru: "Я кормлю грудью", es: "Estoy dando el pecho", ko: "수유 중이에요", de: "Ich stille")
        case .forChild:
            LioShowCardI18n.text(language, en: "It's for a child", zh: "给孩子用", fr: "C'est pour un enfant", ja: "子ども用です", ru: "Для ребёнка", es: "Es para un niño", ko: "어린이용", de: "Für ein Kind")
        }
    }
}

enum LioDrugAllergen: String, CaseIterable, Codable, Identifiable, Sendable {
    case penicillin, cephalosporins, sulfa, aspirin, ibuprofen, codeine
    var id: Self { self }
    var chinese: String {
        switch self {
        case .penicillin: "青霉素"
        case .cephalosporins: "头孢类"
        case .sulfa: "磺胺类"
        case .aspirin: "阿司匹林"
        case .ibuprofen: "布洛芬"
        case .codeine: "可待因"
        }
    }
    var english: String {
        switch self {
        case .penicillin: "Penicillin"
        case .cephalosporins: "Cephalosporins"
        case .sulfa: "Sulfa drugs"
        case .aspirin: "Aspirin"
        case .ibuprofen: "Ibuprofen"
        case .codeine: "Codeine"
        }
    }
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .penicillin:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Pénicilline", ja: "ペニシリン", ru: "Пенициллин", es: "Penicilina", ko: "페니실린", de: "Penicillin")
        case .cephalosporins:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Céphalosporines", ja: "セフェム系（セファロスポリン）", ru: "Цефалоспорины", es: "Cefalosporinas", ko: "세팔로스포린계", de: "Cephalosporine")
        case .sulfa:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Sulfamides", ja: "サルファ剤", ru: "Сульфаниламиды", es: "Sulfamidas", ko: "설파제", de: "Sulfonamide")
        case .aspirin:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Aspirine", ja: "アスピリン", ru: "Аспирин", es: "Aspirina", ko: "아스피린", de: "Aspirin")
        case .ibuprofen:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Ibuprofène", ja: "イブプロフェン", ru: "Ибупрофен", es: "Ibuprofeno", ko: "이부프로펜", de: "Ibuprofen")
        case .codeine:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Codéine", ja: "コデイン", ru: "Кодеин", es: "Codeína", ko: "코데인", de: "Codein")
        }
    }
}

enum LioSpiceLevel: String, CaseIterable, Codable, Identifiable, Sendable {
    case none, mild
    var id: Self { self }
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .none:
            LioShowCardI18n.text(language, en: "Not spicy at all", zh: "完全不辣", fr: "Pas épicé du tout", ja: "辛さなし", ru: "Совсем не острое", es: "Nada picante", ko: "전혀 안 맵게", de: "Gar nicht scharf")
        case .mild:
            LioShowCardI18n.text(language, en: "A little spicy", zh: "微辣", fr: "Légèrement épicé", ja: "少し辛い", ru: "Слегка острое", es: "Poco picante", ko: "약간 맵게", de: "Leicht scharf")
        }
    }
}

/// Food allergens for the restaurant card. To be shared with the ordering line's card for the waiter.
enum LioFoodAllergen: String, CaseIterable, Codable, Identifiable, Sendable {
    case peanut, treeNuts, shellfish, fish, egg, milk, wheat, soy, sesame
    var id: Self { self }
    var chinese: String {
        switch self {
        case .peanut: "花生"
        case .treeNuts: "坚果（核桃、杏仁、腰果等）"
        case .shellfish: "虾蟹贝类"
        case .fish: "鱼"
        case .egg: "鸡蛋"
        case .milk: "牛奶和奶制品"
        case .wheat: "小麦（面粉、面条、酱油）"
        case .soy: "大豆和豆制品"
        case .sesame: "芝麻"
        }
    }
    var english: String {
        switch self {
        case .peanut: "Peanuts"
        case .treeNuts: "Tree nuts (walnuts, almonds, cashews…)"
        case .shellfish: "Shellfish"
        case .fish: "Fish"
        case .egg: "Eggs"
        case .milk: "Milk and dairy"
        case .wheat: "Wheat (flour, noodles, soy sauce)"
        case .soy: "Soy"
        case .sesame: "Sesame"
        }
    }
    /// All 9 allergen names across all 8 traveler languages (keeps `chinese` and `english` verbatim).
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .peanut:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Arachides", ja: "ピーナッツ（落花生）", ru: "Арахис", es: "Cacahuetes", ko: "땅콩", de: "Erdnüsse")
        case .treeNuts:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Fruits à coque (noix, amandes, cajou…)", ja: "ナッツ類（くるみ・アーモンド・カシューなど）", ru: "Орехи (грецкие, миндаль, кешью…)", es: "Frutos secos (nueces, almendras, anacardos…)", ko: "견과류(호두, 아몬드, 캐슈넛 등)", de: "Schalenfrüchte (Walnüsse, Mandeln, Cashews…)")
        case .shellfish:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Crustacés et mollusques", ja: "甲殻類・貝類", ru: "Моллюски и ракообразные", es: "Mariscos", ko: "갑각류·조개류", de: "Schalen- und Krustentiere")
        case .fish:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Poisson", ja: "魚", ru: "Рыба", es: "Pescado", ko: "생선", de: "Fisch")
        case .egg:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Œufs", ja: "卵", ru: "Яйца", es: "Huevos", ko: "달걀", de: "Eier")
        case .milk:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Lait et produits laitiers", ja: "牛乳・乳製品", ru: "Молоко и молочные продукты", es: "Leche y lácteos", ko: "우유 및 유제품", de: "Milch und Milchprodukte")
        case .wheat:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Blé (farine, nouilles, sauce soja)", ja: "小麦（小麦粉・麺・醤油）", ru: "Пшеница (мука, лапша, соевый соус)", es: "Trigo (harina, fideos, salsa de soja)", ko: "밀(밀가루, 면, 간장)", de: "Weizen (Mehl, Nudeln, Sojasauce)")
        case .soy:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Soja", ja: "大豆・大豆製品", ru: "Соя", es: "Soja", ko: "대두 및 콩 제품", de: "Soja")
        case .sesame:
            LioShowCardI18n.text(language, en: english, zh: chinese, fr: "Sésame", ja: "ごま", ru: "Кунжут", es: "Sésamo", ko: "참깨", de: "Sesam")
        }
    }
}

enum LioPaymentWallet: String, CaseIterable, Codable, Identifiable, Sendable {
    case alipay, weixin
    var id: Self { self }
    var chinese: String { self == .alipay ? "支付宝" : "微信支付" }
    var english: String { self == .alipay ? "Alipay" : "Weixin Pay" }
    func title(_ language: LioLanguage) -> String { language == .chinese ? chinese : english }
}

enum LioNearestPlace: String, CaseIterable, Identifiable, Sendable {
    case metro, toilet, atm, pharmacy, hospital, convenienceStore
    var id: Self { self }
    var chinese: String {
        switch self {
        case .metro: "地铁站"
        case .toilet: "洗手间"
        case .atm: "ATM 取款机"
        case .pharmacy: "药店"
        case .hospital: "医院"
        case .convenienceStore: "便利店"
        }
    }
    var english: String {
        switch self {
        case .metro: "metro station"
        case .toilet: "toilet"
        case .atm: "ATM"
        case .pharmacy: "pharmacy"
        case .hospital: "hospital"
        case .convenienceStore: "convenience store"
        }
    }
    func title(_ language: LioLanguage) -> String {
        let en = self == .atm ? "ATM" : english.prefix(1).uppercased() + english.dropFirst()
        switch self {
        case .metro:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Station de métro", ja: "地下鉄の駅", ru: "Станция метро", es: "Estación de metro", ko: "지하철역", de: "U-Bahn-Station")
        case .toilet:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Toilettes", ja: "トイレ", ru: "Туалет", es: "Aseo", ko: "화장실", de: "Toilette")
        case .atm:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Distributeur (ATM)", ja: "ATM", ru: "Банкомат (ATM)", es: "Cajero (ATM)", ko: "ATM", de: "Geldautomat (ATM)")
        case .pharmacy:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Pharmacie", ja: "薬局", ru: "Аптека", es: "Farmacia", ko: "약국", de: "Apotheke")
        case .hospital:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Hôpital", ja: "病院", ru: "Больница", es: "Hospital", ko: "병원", de: "Krankenhaus")
        case .convenienceStore:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Supérette", ja: "コンビニ", ru: "Круглосуточный магазин", es: "Tienda de conveniencia", ko: "편의점", de: "Minimarkt")
        }
    }
}

enum LioExchangeCurrency: String, CaseIterable, Codable, Identifiable, Sendable {
    case usd, eur, gbp, jpy, krw, hkd, aud, cad, sgd
    var id: Self { self }
    var chinese: String {
        switch self {
        case .usd: "美元"
        case .eur: "欧元"
        case .gbp: "英镑"
        case .jpy: "日元"
        case .krw: "韩元"
        case .hkd: "港币"
        case .aud: "澳元"
        case .cad: "加元"
        case .sgd: "新加坡元"
        }
    }
    var english: String {
        switch self {
        case .usd: "US dollars"
        case .eur: "euros"
        case .gbp: "British pounds"
        case .jpy: "Japanese yen"
        case .krw: "Korean won"
        case .hkd: "Hong Kong dollars"
        case .aud: "Australian dollars"
        case .cad: "Canadian dollars"
        case .sgd: "Singapore dollars"
        }
    }
    func title(_ language: LioLanguage) -> String {
        let en = english.prefix(1).uppercased() + english.dropFirst()
        switch self {
        case .usd:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Dollars US", ja: "米ドル", ru: "Доллары США", es: "Dólares estadounidenses", ko: "미국 달러", de: "US-Dollar")
        case .eur:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Euros", ja: "ユーロ", ru: "Евро", es: "Euros", ko: "유로", de: "Euro")
        case .gbp:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Livres sterling", ja: "英ポンド", ru: "Фунты стерлингов", es: "Libras esterlinas", ko: "영국 파운드", de: "Britische Pfund")
        case .jpy:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Yens japonais", ja: "日本円", ru: "Японские иены", es: "Yenes japoneses", ko: "일본 엔", de: "Japanische Yen")
        case .krw:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Wons coréens", ja: "韓国ウォン", ru: "Корейские воны", es: "Wones coreanos", ko: "대한민국 원", de: "Südkoreanische Won")
        case .hkd:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Dollars de Hong Kong", ja: "香港ドル", ru: "Гонконгские доллары", es: "Dólares de Hong Kong", ko: "홍콩 달러", de: "Hongkong-Dollar")
        case .aud:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Dollars australiens", ja: "豪ドル", ru: "Австралийские доллары", es: "Dólares australianos", ko: "호주 달러", de: "Australische Dollar")
        case .cad:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Dollars canadiens", ja: "カナダドル", ru: "Канадские доллары", es: "Dólares canadienses", ko: "캐나다 달러", de: "Kanadische Dollar")
        case .sgd:
            return LioShowCardI18n.text(language, en: en, zh: chinese, fr: "Dollars de Singapour", ja: "シンガポールドル", ru: "Сингапурские доллары", es: "Dólares de Singapur", ko: "싱가포르 달러", de: "Singapur-Dollar")
        }
    }
    /// "1 US dollar", "2 US dollars"; yen and won stay the same.
    func english(amount: String) -> String {
        guard amount == "1" else { return english }
        switch self {
        case .jpy, .krw: return english
        default: return String(english.dropLast())
        }
    }
}

extension String {
    fileprivate var nonEmpty: String? { isEmpty ? nil : self }
}
