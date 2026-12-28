import Foundation

// Menu ordering (点餐模式): photograph a menu, get each dish explained, see which dishes may not suit the
// user's dietary memory, then show staff a Chinese order card. Behind `G2CMenuOrderEnabled`, hidden by default.
//
// Privacy: dietary needs are matched on this device only and never sent with the menu photo. The photo
// goes only to the authorised model relay and is not kept.

// MARK: - Dishes

enum LioMenuSpice: Int, Sendable, CaseIterable, Comparable {
    case notSpicy, mild, medium, hot

    static func < (lhs: Self, rhs: Self) -> Bool { lhs.rawValue < rhs.rawValue }

    func text(_ language: LioLanguage) -> String {
        switch self {
        case .notSpicy:
            switch language {
            case .english: "Not spicy"
            case .chinese: "不辣"
            case .french: "Non épicé"
            case .japanese: "辛くない"
            case .russian: "Неострое"
            case .spanish: "Sin picante"
            case .korean: "안 매움"
            case .german: "Nicht scharf"
            }
        case .mild:
            switch language {
            case .english: "Mildly spicy"
            case .chinese: "微辣"
            case .french: "Légèrement épicé"
            case .japanese: "少し辛い"
            case .russian: "Слабоострое"
            case .spanish: "Poco picante"
            case .korean: "약간 매움"
            case .german: "Leicht scharf"
            }
        case .medium:
            switch language {
            case .english: "Spicy"
            case .chinese: "中辣"
            case .french: "Épicé"
            case .japanese: "中辛"
            case .russian: "Острое"
            case .spanish: "Picante"
            case .korean: "중간 매움"
            case .german: "Scharf"
            }
        case .hot:
            switch language {
            case .english: "Very spicy"
            case .chinese: "很辣"
            case .french: "Très épicé"
            case .japanese: "かなり辛い"
            case .russian: "Очень острое"
            case .spanish: "Muy picante"
            case .korean: "아주 매움"
            case .german: "Sehr scharf"
            }
        }
    }
}

/// Ingredients the model may report. The model says how sure it is; the app never says a dish is free of one.
enum LioMenuIngredient: String, Sendable, CaseIterable {
    case pork, beef, lamb, poultry, fish, shellfish, peanut, treeNut, egg, dairy, gluten, soy, sesame, alcohol,
         coriander, animalBroth

    static let meat: Set<Self> = [.pork, .beef, .lamb, .poultry, .fish, .shellfish]
}

enum LioMenuCertainty: Sendable, Equatable {
    /// A usual ingredient of this dish.
    case likely
    /// Often used (oil, broth, garnish) but not always.
    case possible
}

/// Optional localized dish copy for non-`en`/non-`zh` languages.
/// Missing or blank fields fall back to English (`en`), never to Chinese.
struct LioMenuDishLocalization: Equatable, Sendable {
    var name: String?
    var summary: String?
    var ingredients: String?
    var method: String?
    var portion: String?

    init(
        name: String? = nil,
        summary: String? = nil,
        ingredients: String? = nil,
        method: String? = nil,
        portion: String? = nil
    ) {
        self.name = name
        self.summary = summary
        self.ingredients = ingredients
        self.method = method
        self.portion = portion
    }
}

struct LioMenuDish: Identifiable, Sendable, Equatable {
    let id: String
    /// The dish name as printed, in Chinese. `nil` when the photo could not be read: never guessed.
    let nameZH: String?
    let nameEN: String
    let summaryEN: String
    let summaryZH: String
    let ingredientsEN: String
    let ingredientsZH: String
    let methodEN: String
    let methodZH: String
    let portionEN: String
    let portionZH: String
    /// `nil` when the spice level is not known.
    let spice: LioMenuSpice?
    let contains: [LioMenuIngredient: LioMenuCertainty]
    /// The price exactly as printed, if any.
    let priceText: String?
    /// Optional supplemental explanations keyed by `LioLanguage` (typically `fr`/`ja`/`ru`/`es`/`ko`).
    /// Missing or whitespace-only entries always fall back to the English (`en`) fields.
    var localizations: [LioLanguage: LioMenuDishLocalization] = [:]

    /// A missing or blank Chinese name is unreadable, whatever else came back.
    var isLegible: Bool { !(nameZH ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    func localizedName(_ language: LioLanguage) -> String {
        switch language {
        case .chinese:
            return Self.nonBlank(nameZH) ?? nameEN
        case .english:
            return nameEN
        default:
            return Self.nonBlank(localizations[language]?.name) ?? nameEN
        }
    }

    func localizedSummary(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: return summaryZH
        case .english: return summaryEN
        default: return Self.nonBlank(localizations[language]?.summary) ?? summaryEN
        }
    }

    func localizedIngredients(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: return ingredientsZH
        case .english: return ingredientsEN
        default: return Self.nonBlank(localizations[language]?.ingredients) ?? ingredientsEN
        }
    }

    func localizedMethod(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: return methodZH
        case .english: return methodEN
        default: return Self.nonBlank(localizations[language]?.method) ?? methodEN
        }
    }

    func localizedPortion(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: return portionZH
        case .english: return portionEN
        default: return Self.nonBlank(localizations[language]?.portion) ?? portionEN
        }
    }

    private static func nonBlank(_ value: String?) -> String? {
        guard let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }
}

struct LioMenuReading: Sendable, Equatable {
    let dishes: [LioMenuDish]
    /// The menu had more lines than one reading covers; only the first ones are shown.
    var truncated = false
    /// Made-up Debug data; the screen says so.
    var isSample = false
}

// MARK: - Dietary needs

/// One saved memory row, as `slot` and the user's own words.
struct LioMenuDietNote: Sendable, Equatable {
    let slot: String
    let text: String
}

/// The user picks their needs on the page. Saved memory can only pre-select "no spicy food": the only food
/// memory with that meaning is `diet.spicy`. `diet.taste` is taste and cuisine, not a restriction, and health
/// memory is sensitive, so neither is ever read here. Nothing read here is stored or sent.
enum LioMenuMemory {
    static let spicySlot = "diet.spicy"

    /// The memory words that say the user avoids spicy food, or `nil`.
    static func noSpicySource(_ notes: [LioMenuDietNote]) -> String? {
        notes.first { $0.slot == spicySlot && avoidsSpice($0.text) }?.text
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private static let avoid = [
        // zh (Simplified Chinese)
        "不吃辣", "不能吃辣", "不可以吃辣", "吃不了辣", "不要辣", "不辣", "忌辣", "怕辣", "少辣", "微辣",
        // en (English)
        "no spicy", "not spicy", "non-spicy", "avoid spicy", "don't eat spicy", "do not eat spicy",
        "can't eat spicy", "cannot eat spicy", "can't handle spicy", "cannot handle spicy",
        "no chili", "no chilli", "mild",
        // fr (French)
        "pas épicé", "pas epice", "non épicé", "non epice", "peu épicé", "peu epice",
        "pas trop épicé", "pas trop epice", "sans piment", "pas de piment", "aucun piment",
        "ne mange pas épicé", "ne mange pas epice", "ne mange pas de piment",
        "ne supporte pas le piment", "ne supporte pas épicé", "ne supporte pas epice",
        "n'aime pas épicé", "n'aime pas epice", "n'aime pas le piment",
        "éviter le piment", "eviter le piment", "éviter épicé", "eviter epice",
        // ja (Japanese)
        "辛くない", "からくない", "辛いの苦手", "辛いのが苦手", "辛いのは苦手", "辛いもの苦手", "辛いものは苦手",
        "辛さは苦手", "辛口苦手", "辛いのダメ", "辛いのだめ", "辛いのがダメ", "辛いのはダメ",
        "辛いものダメ", "辛いものだめ", "辛いものはダメ", "辛いものはだめ",
        "辛いの食べられない", "辛いもの食べられない", "辛いのが食べられない", "辛いの食べれません",
        "辛いの無理", "辛いのが無理", "辛いのは無理", "辛いもの無理", "辛いものは無理",
        "辛さ控えめ", "辛みなし", "辛さなし", "辛さゼロ",
        "唐辛子なし", "唐辛子抜き", "唐辛子ぬき", "トウガラシなし",
        "激辛不可", "辛い料理不可", "辛口不可", "辛いのng", "辛いものng",
        "辛いのは避け", "辛いの避け", "甘口", "微辛", "少し辛",
        // ru (Russian)
        "не острый", "не острое", "не острая", "не острые",
        "неострый", "неострое", "неострая", "неострые",
        "без острого", "без перца", "без чили",
        "не ем острое", "не переношу острое", "не люблю острое", "нельзя острое",
        "избегаю острое", "избегаю острого", "минимум острого",
        "слабоострое", "слабоострый", "слабо острое", "менее острое",
        "поменьше острого", "не слишком остро", "не очень остро",
        // es (Spanish)
        "sin picante", "no picante", "nada picante", "nada de picante",
        "no como picante", "no puedo comer picante", "no soporto el picante",
        "no tolero el picante", "no me gusta el picante",
        "sin chile", "sin ají", "sin aji", "sin guindilla",
        "evitar picante", "evito el picante", "poco picante", "no muy picante",
        "muy suave", "solo suave", "sólo suave", "prefiero suave",
        // ko (Korean)
        "안 매운", "안매운", "안 맵게", "안맵게", "안 매워", "안매워",
        "맵지 않", "맵지않", "덜 맵게", "덜맵게", "조금만 맵", "약하게 맵",
        "순한 맛", "순한맛", "자극적이지 않",
        "매운 거 못", "매운거 못", "매운 것 못", "매운것 못", "매운 건 못", "매운건 못",
        "매운 걸 못", "매운걸 못", "매운 음식 못", "매운음식 못", "매운 거 잘 못", "매운거 잘 못",
        "매운 거 안 먹", "매운거 안 먹", "매운 것 안 먹", "매운것 안 먹",
        "매운 건 안 먹", "매운건 안 먹", "매운 음식 안 먹", "매운음식 안 먹",
        "매운 거 싫", "매운거 싫", "매운 것 싫", "매운것 싫",
        "매운 거 피", "매운거 피", "매운 거 어려", "매운거 어려",
        "매운맛 빼", "매운맛 없", "매운맛 금지",
        "고추 빼", "고추빼", "고추 없", "고추없",
        // de (German)
        "nicht scharf", "kein scharf", "keine schärfe", "keine schaerfe",
        "ohne scharf", "ohne schärfe", "ohne schaerfe",
        "ohne chili", "kein chili", "keine chili",
        "nicht zu scharf", "wenig scharf", "kaum scharf",
        "vertrage kein scharf", "vertrage keine schärfe", "vertrage keine schaerfe",
        "esse nicht scharf", "esse kein scharf",
        "mag nicht scharf", "mag kein scharf", "mag keine schärfe", "mag keine schaerfe",
        "vermeide scharf", "vermeide schärfe", "vermeide schaerfe",
    ]

    /// Positive expressions that contain an avoid substring and must be masked out before matching.
    private static let negatedAvoidPhrases = [
        // zh: "不怕辣" (not afraid of spice) contains "怕辣".
        "不怕辣",
        // ja: "辛くないと物足りない" (not satisfying unless spicy) / "苦手じゃない" / "甘口は苦手".
        "辛くないと", "苦手じゃない", "苦手ではない", "甘口は苦手", "甘口苦手",
        // ko: "안 매운 건 싫어" (dislikes non-spicy food).
        "안 매운 건 싫", "안매운건 싫", "안 매운 거 싫", "안매운거 싫",
        // de: "nicht scharf genug" (not spicy enough).
        "nicht scharf genug",
    ]

    /// Any avoiding form counts, even beside a positive one ("不能吃辣" contains "能吃辣"): when unsure,
    /// "no spicy" is the safer reading, and the user sees the memory words and can untick it.
    static func avoidsSpice(_ text: String) -> Bool {
        var value = text.precomposedStringWithCanonicalMapping
            .lowercased()
            .replacingOccurrences(of: "’", with: "'")
        for phrase in negatedAvoidPhrases {
            value = value.replacingOccurrences(of: phrase, with: "〇")
        }
        return avoid.contains(where: value.contains)
    }
}

// MARK: - Flags

enum LioMenuFlag: Hashable, Sendable {
    /// Clearly against a preference (spicy, pork for halal, meat for vegetarian).
    case unsuitable(LioDietaryNeed)
    /// Might be against a preference; ask staff.
    case check(LioDietaryNeed)
    /// Might contain an allergen; ask staff. Allergies never get a stronger or weaker wording.
    case mayContain(LioDietaryNeed)
    /// The dish name could not be read; ask staff.
    case unreadable

    var isWarning: Bool {
        if case .unsuitable = self { true } else { false }
    }

    func text(_ language: LioLanguage) -> String {
        switch self {
        case .unsuitable(let restriction):
            let name = LioMenuCopy.dietaryNeed(restriction, language)
            return switch language {
            case .english: "Not suitable: \(name)"
            case .chinese: "不适合「\(name)」"
            case .french: "Non adapté : \(name)"
            case .japanese: "不向き：\(name)"
            case .russian: "Не подходит: \(name)"
            case .spanish: "No adecuado: \(name)"
            case .korean: "부적합: \(name)"
            case .german: "Nicht geeignet: \(name)"
            }
        case .check(let restriction):
            let name = LioMenuCopy.dietaryNeed(restriction, language)
            return switch language {
            case .english: "May not suit \(name) — please check with staff"
            case .chinese: "可能不适合「\(name)」，请向服务员确认"
            case .french: "Peut ne pas convenir (\(name)) — veuillez vérifier auprès du personnel"
            case .japanese: "「\(name)」に合わない可能性があります。店員にご確認ください"
            case .russian: "Может не подойти (\(name)) — уточните у персонала"
            case .spanish: "Puede no ser adecuado para \(name): consulta con el personal"
            case .korean: "「\(name)」에 맞지 않을 수 있습니다. 직원에게 확인하세요"
            case .german: "Möglicherweise nicht geeignet (\(name)) – bitte beim Personal nachfragen"
            }
        case .mayContain(let restriction):
            let item = LioMenuCopy.allergen(restriction, language)
            return switch language {
            case .english: "May contain \(item) — please check with staff"
            case .chinese: "可能含有\(item)，请向服务员确认"
            case .french: "Peut contenir : \(item) — veuillez vérifier auprès du personnel"
            case .japanese: "\(item)を含む可能性があります。店員にご確認ください"
            case .russian: "Может содержать: \(item) — уточните у персонала"
            case .spanish: "Puede contener \(item): consulta con el personal"
            case .korean: "\(item)이(가) 들어 있을 수 있습니다. 직원에게 확인하세요"
            case .german: "Kann \(item) enthalten – bitte beim Personal nachfragen"
            }
        case .unreadable:
            return switch language {
            case .english: "Couldn't read this — please ask staff"
            case .chinese: "看不清，请问服务员"
            case .french: "Illisible — demandez au personnel"
            case .japanese: "判読できません。店員にお尋ねください"
            case .russian: "Неразборчиво — спросите у персонала"
            case .spanish: "No se pudo leer: pregunta al personal"
            case .korean: "잘 보이지 않습니다. 직원에게 물어보세요"
            case .german: "Nicht lesbar – bitte das Personal fragen"
            }
        }
    }

    static func flags(for dish: LioMenuDish, restrictions: [LioDietaryNeed]) -> [LioMenuFlag] {
        guard dish.isLegible else { return [.unreadable] }
        return restrictions.compactMap { flag(for: dish, restriction: $0) }
    }

    private static func flag(for dish: LioMenuDish, restriction: LioDietaryNeed) -> LioMenuFlag? {
        let contains = dish.contains
        func graded(_ ingredients: Set<LioMenuIngredient>) -> LioMenuFlag? {
            let found = ingredients.compactMap { contains[$0] }
            if found.contains(.likely) { return .unsuitable(restriction) }
            return found.isEmpty ? nil : .check(restriction)
        }
        switch restriction {
        case .noSpicy:
            guard let spice = dish.spice else { return .check(restriction) }
            switch spice {
            case .notSpicy: return nil
            case .mild: return .check(restriction)
            case .medium, .hot: return .unsuitable(restriction)
            }
        case .halal:
            if contains[.pork] == .likely { return .unsuitable(restriction) }
            // Whether other meat is halal cannot be read from a menu.
            let questions: Set<LioMenuIngredient> = [.pork, .beef, .lamb, .poultry, .alcohol, .animalBroth]
            return questions.contains { contains[$0] != nil } ? .check(restriction) : nil
        case .vegetarian:
            if let meat = graded(LioMenuIngredient.meat) { return meat }
            return contains[.animalBroth] != nil ? .check(restriction) : nil
        case .noPork: return graded([.pork])
        case .noBeef: return graded([.beef])
        case .noAlcohol: return graded([.alcohol])
        case .noCoriander:
            // Coriander is a garnish staff can leave out.
            return contains[.coriander] != nil ? .check(restriction) : nil
        case .treeNut:
            // Many people with a nut allergy also avoid peanuts, and menus mix them up.
            return contains[.treeNut] != nil || contains[.peanut] != nil ? .mayContain(restriction) : nil
        case .peanut, .shellfish, .fish, .egg, .dairy, .gluten, .soy, .sesame:
            return contains[allergen(restriction)] != nil ? .mayContain(restriction) : nil
        }
    }

    private static func allergen(_ restriction: LioDietaryNeed) -> LioMenuIngredient {
        switch restriction {
        case .peanut: .peanut
        case .treeNut: .treeNut
        case .shellfish: .shellfish
        case .fish: .fish
        case .egg: .egg
        case .dairy: .dairy
        case .gluten: .gluten
        case .soy: .soy
        default: .sesame
        }
    }
}

// MARK: - Order card

/// A Chinese note for staff, with its English meaning for the user.
enum LioMenuNote: Hashable, Sendable {
    case lessSpicy, noScallion, noMSG, lessOil
    /// A dietary need, written as the shared staff sentence.
    case need(LioDietaryNeed)

    /// Everyday requests offered on every card.
    static let common: [LioMenuNote] = [.need(.noSpicy), .lessSpicy, .need(.noCoriander), .noScallion, .noMSG, .lessOil]

    var id: String {
        switch self {
        case .lessSpicy: "lessSpicy"
        case .noScallion: "noScallion"
        case .noMSG: "noMSG"
        case .lessOil: "lessOil"
        case .need(let need): need.rawValue
        }
    }

    var chinese: String {
        switch self {
        case .lessSpicy: "请少放辣。"
        case .noScallion: "请不要放葱。"
        case .noMSG: "请不要放味精。"
        case .lessOil: "请少放油。"
        case .need(let need): need.staffSentenceZH
        }
    }

    var english: String {
        switch self {
        case .lessSpicy: "Less chilli, please."
        case .noScallion: "No spring onion, please."
        case .noMSG: "No MSG, please."
        case .lessOil: "Less oil, please."
        case .need(let need): need.staffSentenceEN
        }
    }

    func text(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: return chinese
        case .english: return english
        case .french, .japanese, .russian, .spanish, .korean, .german:
            switch self {
            case .lessSpicy:
                return switch language {
                case .french: "Moins de piment, s’il vous plaît."
                case .japanese: "辛さを控えめにしてください。"
                case .russian: "Поменьше острого, пожалуйста."
                case .spanish: "Menos picante, por favor."
                case .korean: "덜 맵게 해 주세요."
                case .german: "Bitte weniger scharf."
                default: english
                }
            case .noScallion:
                return switch language {
                case .french: "Sans ciboule, s’il vous plaît."
                case .japanese: "ねぎを抜いてください。"
                case .russian: "Без зелёного лука, пожалуйста."
                case .spanish: "Sin cebollino, por favor."
                case .korean: "파는 빼 주세요."
                case .german: "Bitte ohne Frühlingszwiebeln."
                default: english
                }
            case .noMSG:
                return switch language {
                case .french: "Sans glutamate (MSG), s’il vous plaît."
                case .japanese: "うま味調味料を入れないでください。"
                case .russian: "Без глутамата натрия, пожалуйста."
                case .spanish: "Sin glutamato (MSG), por favor."
                case .korean: "조미료(MSG)는 빼 주세요."
                case .german: "Bitte ohne Glutamat (MSG)."
                default: english
                }
            case .lessOil:
                return switch language {
                case .french: "Moins d’huile, s’il vous plaît."
                case .japanese: "油を控えめにしてください。"
                case .russian: "Поменьше масла, пожалуйста."
                case .spanish: "Menos aceite, por favor."
                case .korean: "기름을 적게 넣어 주세요."
                case .german: "Bitte weniger Öl."
                default: english
                }
            case .need(let need):
                return LioMenuCopy.staffSentence(for: need, language: language)
            }
        }
    }

    static func suggested(for needs: [LioDietaryNeed]) -> [LioMenuNote] { needs.map { .need($0) } }
}

struct LioMenuOrder: Equatable, Sendable {
    static let maximumQuantity = 20

    private(set) var dishIDs: [String] = []
    private(set) var quantities: [String: Int] = [:]
    private(set) var notes: [LioMenuNote] = []

    var isEmpty: Bool { dishIDs.isEmpty }
    var count: Int { quantities.values.reduce(0, +) }

    func quantity(of dish: LioMenuDish) -> Int { quantities[dish.id] ?? 0 }

    /// Only dishes whose Chinese name was read can go on the card.
    mutating func add(_ dish: LioMenuDish) {
        guard dish.isLegible else { return }
        let current = quantity(of: dish)
        guard current < Self.maximumQuantity else { return }
        if current == 0 { dishIDs.append(dish.id) }
        quantities[dish.id] = current + 1
    }

    mutating func remove(_ dish: LioMenuDish) {
        let current = quantity(of: dish)
        guard current > 0 else { return }
        if current == 1 {
            quantities[dish.id] = nil
            dishIDs.removeAll { $0 == dish.id }
        } else {
            quantities[dish.id] = current - 1
        }
    }

    func has(_ note: LioMenuNote) -> Bool { notes.contains(note) }

    mutating func toggle(_ note: LioMenuNote) {
        if let index = notes.firstIndex(of: note) { notes.remove(at: index) } else { notes.append(note) }
    }

    struct Card: Equatable, Sendable {
        let greeting = "您好，我想点这些菜："
        let lines: [String]
        /// Full sentences, one per line.
        let notes: [String]
        let closing = "谢谢！"
        /// What the card says, for the traveller.
        var englishLines: [String] = []
        var englishNotes: [String] = []
        /// Traveller-side localized explanation strings (never shown on the pure-Chinese bright face).
        var travellerGreeting: String = "Hello, I'd like to order:"
        var travellerLines: [String]? = nil
        var travellerNotes: [String]? = nil

        /// The shared show card (#1611): dishes largest, needs and thanks under them, traveller gloss small.
        var showCard: LioShowCardContent {
            // With no dish the greeting is the main line, so it is not repeated above it.
            LioShowCardContent(leadZH: lines.isEmpty ? nil : greeting,
                               mainZH: lines.isEmpty ? greeting : lines.joined(separator: "\n"),
                               detailsZH: notes + [closing],
                               english: [travellerGreeting] + (travellerLines ?? englishLines) + (travellerNotes ?? englishNotes))
        }
    }

    func card(in reading: LioMenuReading) -> Card {
        card(in: reading, language: .english)
    }

    func card(in reading: LioMenuReading, language: LioLanguage) -> Card {
        var dishesByID: [String: LioMenuDish] = [:]
        for dish in reading.dishes where dish.isLegible && dishesByID[dish.id] == nil {
            dishesByID[dish.id] = dish
        }
        let ordered = dishIDs.compactMap { id in dishesByID[id].map { ($0, quantities[id] ?? 0) } }
        let useEnglishGloss = language == .english || language == .chinese
        let englishLines = ordered.map { "\($0.0.nameEN.isEmpty ? ($0.0.nameZH ?? "") : $0.0.nameEN) × \($0.1)" }
        let englishNotes = notes.map(\.english)
        let localizedLines = ordered.map { pair -> String in
            let name = pair.0.localizedName(language)
            let display = name.isEmpty ? (pair.0.nameZH ?? "") : name
            return "\(display) × \(pair.1)"
        }
        let localizedNotes = notes.map { $0.text(language) }
        return Card(
            lines: ordered.map { "\($0.0.nameZH ?? "") × \($0.1)" },
            notes: notes.map(\.chinese),
            englishLines: englishLines,
            englishNotes: englishNotes,
            travellerGreeting: useEnglishGloss ? "Hello, I'd like to order:" : LioMenuCopy.cardTravellerGreeting(language),
            travellerLines: useEnglishGloss ? nil : localizedLines,
            travellerNotes: useEnglishGloss ? nil : localizedNotes
        )
    }

    func subtotal(in reading: LioMenuReading) -> LioMenuSubtotal {
        var byID: [String: LioMenuDish] = [:]
        for dish in reading.dishes where dish.isLegible && byID[dish.id] == nil {
            byID[dish.id] = dish
        }
        var knownTotal: Decimal?
        var unknownPriceCount = 0
        for id in dishIDs {
            let quantity = quantities[id] ?? 0
            guard quantity > 0 else { continue }
            guard let dish = byID[id], let unitPrice = LioMenuSubtotal.parseCNYPrice(dish.priceText) else {
                unknownPriceCount += quantity
                continue
            }
            let lineTotal = unitPrice * Decimal(quantity)
            let nextTotal = (knownTotal ?? .zero) + lineTotal
            guard !lineTotal.isNaN, !nextTotal.isNaN else {
                unknownPriceCount += quantity
                continue
            }
            knownTotal = nextTotal
        }
        return LioMenuSubtotal(knownTotal: knownTotal, unknownPriceCount: unknownPriceCount)
    }
}

/// Confirmable subtotal for selected menu dishes. Items with missing, ambiguous, range, or by-weight prices
/// are never counted as 0 CNY; they are tracked separately via `unknownPriceCount`.
struct LioMenuSubtotal: Equatable, Sendable {
    /// Bounds manual quote and menu price strings to prevent pathological `Decimal` parsing/overflow.
    static let maxPriceTextLength = 32

    /// Sum of ordered portions with a verified single CNY price, or `nil` if no ordered item has a known price.
    let knownTotal: Decimal?
    /// Number of ordered portions whose unit price could not be confirmed.
    let unknownPriceCount: Int

    var hasUnpricedItems: Bool { unknownPriceCount > 0 }

    func formattedSummary(_ language: LioLanguage) -> String {
        switch (knownTotal, unknownPriceCount) {
        case (nil, 0):
            return switch language {
            case .english: "No items selected"
            case .chinese: "未选择菜品"
            case .french: "Aucun plat sélectionné"
            case .japanese: "料理が選択されていません"
            case .russian: "Блюда не выбраны"
            case .spanish: "No hay platos seleccionados"
            case .korean: "선택한 요리가 없습니다"
            case .german: "Keine Gerichte ausgewählt"
            }
        case (let total?, 0):
            return Self.formatCNY(total)
        case (nil, let count):
            let forms: LioPluralForms = switch language {
            case .english:
                LioPluralForms(one: "{count} item to confirm price", other: "{count} items to confirm price")
            case .chinese:
                LioPluralForms(other: "{count} 项待确认价格")
            case .french:
                LioPluralForms(one: "{count} plat au prix à confirmer", other: "{count} plats au prix à confirmer")
            case .japanese:
                LioPluralForms(other: "価格確認が必要な料理 {count} 品")
            case .russian:
                LioPluralForms(
                    one: "{count} позиция — цену уточнить",
                    few: "{count} позиции — цену уточнить",
                    many: "{count} позиций — цену уточнить",
                    other: "{count} позиции — цену уточнить"
                )
            case .spanish:
                LioPluralForms(one: "{count} plato con precio por confirmar", other: "{count} platos con precio por confirmar")
            case .korean:
                LioPluralForms(other: "가격 확인 필요 {count}개")
            case .german:
                LioPluralForms(one: "{count} Gericht – Preis bestätigen", other: "{count} Gerichte – Preis bestätigen")
            }
            return LioLocalizer.interpolate(
                forms.resolve(count: count, for: language),
                arguments: ["count": "\(count)"]
            )
        case (let total?, let count):
            let formatted = Self.formatCNY(total)
            let forms: LioPluralForms = switch language {
            case .english:
                LioPluralForms(one: "{total} known + {count} item to confirm price", other: "{total} known + {count} items to confirm price")
            case .chinese:
                LioPluralForms(other: "已知小计 {total} + {count} 项待确认价格")
            case .french:
                LioPluralForms(one: "{total} connu + {count} plat au prix à confirmer", other: "{total} connu + {count} plats au prix à confirmer")
            case .japanese:
                LioPluralForms(other: "確認済み {total} ＋ 価格要確認 {count} 品")
            case .russian:
                LioPluralForms(
                    one: "{total} известно + {count} позиция — цену уточнить",
                    few: "{total} известно + {count} позиции — цену уточнить",
                    many: "{total} известно + {count} позиций — цену уточнить",
                    other: "{total} известно + {count} позиции — цену уточнить"
                )
            case .spanish:
                LioPluralForms(one: "{total} confirmado + {count} plato con precio por confirmar", other: "{total} confirmado + {count} platos con precio por confirmar")
            case .korean:
                LioPluralForms(other: "확인된 금액 {total} + 가격 확인 필요 {count}개")
            case .german:
                LioPluralForms(one: "{total} bekannt + {count} Gericht – Preis bestätigen", other: "{total} bekannt + {count} Gerichte – Preis bestätigen")
            }
            return LioLocalizer.interpolate(
                forms.resolve(count: count, for: language),
                arguments: ["total": formatted, "count": "\(count)"]
            )
        }
    }

    static func formatCNY(_ amount: Decimal) -> String {
        var value = amount
        var rounded = Decimal()
        NSDecimalRound(&rounded, &value, 2, .plain)
        var truncated = Decimal()
        NSDecimalRound(&truncated, &rounded, 0, .down)
        return LioCachedFormatters.formatCNY(rounded: rounded, whole: truncated == rounded)
    }

    /// Parses only unambiguous single-amount positive CNY prices (e.g. `¥38`, `￥12.50`, `CNY 28`, `38元`).
    /// Uncertain (`¥4?`), range (`¥38-58`), by-weight (`¥38/斤`), non-CNY (`$10`), zero, and negative values return `nil`.
    static func parseCNYPrice(_ raw: String?) -> Decimal? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty,
              trimmed.count <= Self.maxPriceTextLength else {
            return nil
        }
        guard let match = trimmed.wholeMatch(of: #/(?i)(?:[¥￥]|(?:RMB|CNY)\s*)?(\d+(?:\.\d{1,2})?)\s*元?/#),
              let value = Decimal(string: String(match.1), locale: Locale(identifier: "en_US_POSIX")),
              !value.isNaN,
              value > 0 else {
            return nil
        }
        return value
    }
}

// MARK: - Service

struct LioMenuService: Sendable {
    let read: @MainActor @Sendable (Data) async throws -> LioMenuReading

    /// The service for this build, or `nil` to hide the tool. The real relay is connected after JT approves the
    /// model authorisation; until then only Debug's `--lio-menu-preview` shows sample data.
    static func fromBuild(arguments: [String] = ProcessInfo.processInfo.arguments,
                          info: [String: Any]? = Bundle.main.infoDictionary,
                          relay: LioMenuService? = nil) -> LioMenuService? {
        #if DEBUG
        if arguments.contains("--lio-menu-preview") { return .preview }
        #endif
        guard info?["G2CMenuOrderEnabled"] as? String == "YES" else { return nil }
        return relay
    }
}

// MARK: - 8-language copy

/// Eight-language UI copy for Menu Helper (`LioMenuOrderView` and `LioMenuOrder`).
/// `zh` and `en` preserve existing copy verbatim.
enum LioMenuCopy {
    static func navigationTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Menu Helper"
        case .chinese: "点餐"
        case .french: "Aide au menu"
        case .japanese: "注文サポート"
        case .russian: "Помощник по меню"
        case .spanish: "Ayuda con el menú"
        case .korean: "주문 도우미"
        case .german: "Menühilfe"
        }
    }

    static func newMenu(_ language: LioLanguage) -> String {
        switch language {
        case .english: "New menu"
        case .chinese: "换一份"
        case .french: "Nouveau menu"
        case .japanese: "別のメニュー"
        case .russian: "Другое меню"
        case .spanish: "Nuevo menú"
        case .korean: "다른 메뉴"
        case .german: "Neue Speisekarte"
        }
    }

    static func showStaffOrder(_ count: Int, language: LioLanguage) -> String {
        let forms: LioPluralForms = switch language {
        case .english: LioPluralForms(other: "Show staff my order ({count})")
        case .chinese: LioPluralForms(other: "给服务员看（{count} 份）")
        case .french: LioPluralForms(one: "Montrer ma commande ({count})", other: "Montrer ma commande ({count})")
        case .japanese: LioPluralForms(other: "店員に見せる（{count} 品）")
        case .russian:
            LioPluralForms(
                one: "Показать заказ ({count} шт.)",
                few: "Показать заказ ({count} шт.)",
                many: "Показать заказ ({count} шт.)",
                other: "Показать заказ ({count} шт.)"
            )
        case .spanish: LioPluralForms(other: "Mostrar mi pedido ({count})")
        case .korean: LioPluralForms(other: "직원에게 보여주기 ({count}개)")
        case .german: LioPluralForms(other: "Bestellung zeigen ({count})")
        }
        return LioLocalizer.interpolate(forms.resolve(count: count, for: language), arguments: ["count": "\(count)"])
    }

    static func readingMenu(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Reading the menu…"
        case .chinese: "正在识别菜单…"
        case .french: "Lecture du menu…"
        case .japanese: "メニューを読み取り中…"
        case .russian: "Распознавание меню…"
        case .spanish: "Leyendo el menú…"
        case .korean: "메뉴 인식 중…"
        case .german: "Speisekarte wird gelesen…"
        }
    }

    static func photographMenu(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Photograph menu"
        case .chinese: "拍菜单"
        case .french: "Photographier"
        case .japanese: "メニューを撮影"
        case .russian: "Снять меню"
        case .spanish: "Fotografiar"
        case .korean: "메뉴 촬영"
        case .german: "Speisekarte fotografieren"
        }
    }

    static func choosePhoto(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Choose photo"
        case .chinese: "从相册选"
        case .french: "Choisir photo"
        case .japanese: "写真を選ぶ"
        case .russian: "Выбрать фото"
        case .spanish: "Elegir foto"
        case .korean: "사진 선택"
        case .german: "Foto wählen"
        }
    }

    static func cameraUnavailable(_ language: LioLanguage) -> String {
        switch language {
        case .english: "This device can't take photos here. Choose a photo instead."
        case .chinese: "此设备暂时无法拍照，可以从相册选图。"
        case .french: "Cet appareil ne peut pas prendre de photo ici. Choisissez une photo."
        case .japanese: "この端末では現在撮影できません。写真ライブラリから選んでください。"
        case .russian: "На этом устройстве нельзя сделать фото. Выберите изображение из галереи."
        case .spanish: "Este dispositivo no puede hacer fotos aquí. Elige una foto."
        case .korean: "이 기기에서는 지금 촬영할 수 없습니다. 사진 보관함에서 선택해 주세요."
        case .german: "Dieses Gerät kann hier keine Fotos aufnehmen. Wähle stattdessen ein Foto aus."
        }
    }

    static func cameraPermissionDenied(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Allow camera access in Settings to take a photo."
        case .chinese: "如需拍照，请在设置中允许使用相机。"
        case .french: "Autorisez la caméra dans Réglages pour prendre une photo."
        case .japanese: "撮影するには、設定でカメラへのアクセスを許可してください。"
        case .russian: "Разрешите доступ к камере в Настройках, чтобы сделать фото."
        case .spanish: "Permite el acceso a la cámara en Ajustes para hacer una foto."
        case .korean: "사진을 찍으려면 설정에서 카메라 접근을 허용해 주세요."
        case .german: "Erlaube den Kamerazugriff in den Einstellungen, um ein Foto aufzunehmen."
        }
    }

    static func failureMessage(_ failure: LioMenuFailure, language: LioLanguage) -> String {
        switch failure {
        case .signInRequired:
            switch language {
            case .english: "Sign in to read menus."
            case .chinese: "登录后才能识别菜单。"
            case .french: "Connectez-vous pour lire des menus."
            case .japanese: "メニューを読むにはサインインしてください。"
            case .russian: "Войдите, чтобы распознавать меню."
            case .spanish: "Inicia sesión para leer menús."
            case .korean: "메뉴를 인식하려면 로그인해 주세요."
            case .german: "Melde dich an, um Speisekarten zu lesen."
            }
        case .notEnabled:
            switch language {
            case .english: "Menu reading isn't available for this account yet."
            case .chinese: "这个账号暂时还不能识别菜单。"
            case .french: "La lecture de menu n’est pas encore disponible pour ce compte."
            case .japanese: "このアカウントではまだメニュー読み取りを利用できません。"
            case .russian: "Распознавание меню пока недоступно для этого аккаунта."
            case .spanish: "La lectura de menús aún no está disponible para esta cuenta."
            case .korean: "이 계정에서는 아직 메뉴 인식을 사용할 수 없습니다."
            case .german: "Das Lesen von Speisekarten ist für dieses Konto noch nicht verfügbar."
            }
        case .quota:
            switch language {
            case .english: "Menu reading has reached its limit for now. Try again later."
            case .chinese: "菜单识别暂时达到上限，请稍后再试。"
            case .french: "La limite de lecture de menus est atteinte pour le moment. Réessayez plus tard."
            case .japanese: "メニュー読み取りの利用上限に達しました。しばらくしてからお試しください。"
            case .russian: "Лимит распознавания меню временно исчерпан. Попробуйте позже."
            case .spanish: "Se alcanzó el límite de lectura de menús por ahora. Inténtalo más tarde."
            case .korean: "메뉴 인식 사용 한도에 도달했습니다. 잠시 후 다시 시도해 주세요."
            case .german: "Das Limit für Speisekarten-Scans ist vorerst erreicht. Versuche es später erneut."
            }
        case .timedOut:
            switch language {
            case .english: "That took too long. Try again."
            case .chinese: "识别超时了，请再试一次。"
            case .french: "La lecture a pris trop de temps. Réessayez."
            case .japanese: "時間がかかりすぎました。もう一度お試しください。"
            case .russian: "Слишком долгое ожидание. Попробуйте снова."
            case .spanish: "Tardó demasiado. Inténtalo de nuevo."
            case .korean: "시간이 초과되었습니다. 다시 시도해 주세요."
            case .german: "Das hat zu lange gedauert. Versuche es erneut."
            }
        case .offline:
            switch language {
            case .english: "No connection. Check your network and try again."
            case .chinese: "没有网络，请检查网络后再试。"
            case .french: "Aucune connexion. Vérifiez votre réseau et réessayez."
            case .japanese: "オフラインです。ネットワークを確認して再試行してください。"
            case .russian: "Нет подключения. Проверьте сеть и попробуйте снова."
            case .spanish: "Sin conexión. Comprueba tu red e inténtalo de nuevo."
            case .korean: "연결이 없습니다. 네트워크를 확인하고 다시 시도해 주세요."
            case .german: "Keine Verbindung. Prüfe dein Netzwerk und versuche es erneut."
            }
        case .unreadablePhoto:
            switch language {
            case .english: "Couldn't open this photo. Try another one."
            case .chinese: "这张照片打不开，请换一张。"
            case .french: "Impossible d’ouvrir cette photo. Essayez-en une autre."
            case .japanese: "この写真を開けませんでした。別の写真をお試しください。"
            case .russian: "Не удалось открыть это фото. Попробуйте другое."
            case .spanish: "No se pudo abrir esta foto. Prueba con otra."
            case .korean: "이 사진을 열 수 없습니다. 다른 사진으로 시도해 주세요."
            case .german: "Dieses Foto konnte nicht geöffnet werden. Versuche ein anderes."
            }
        case .alreadyUsed, .unavailable:
            switch language {
            case .english: "Couldn't read this menu right now. Try again, or take a clearer, flatter photo."
            case .chinese: "暂时无法识别这份菜单。请再试一次，或换一张更清楚、更平整的照片。"
            case .french: "Impossible de lire ce menu pour le moment. Réessayez ou prenez une photo plus nette et bien à plat."
            case .japanese: "現在このメニューを読み取れません。もう一度試すか、より鮮明で平らな写真をお使いください。"
            case .russian: "Сейчас не удалось распознать это меню. Попробуйте снова или сделайте более чёткое и ровное фото."
            case .spanish: "No se pudo leer este menú ahora. Inténtalo de nuevo o haz una foto más nítida y plana."
            case .korean: "지금은 이 메뉴를 인식할 수 없습니다. 다시 시도하거나 더 선명하고 평평하게 찍은 사진을 사용해 주세요."
            case .german: "Diese Speisekarte konnte gerade nicht gelesen werden. Versuche es erneut oder mach ein schärferes, gerades Foto."
            }
        }
    }

    static func introTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Photograph a Chinese menu"
        case .chinese: "拍一张中文菜单"
        case .french: "Photographiez un menu chinois"
        case .japanese: "中国語メニューを撮影"
        case .russian: "Сфотографируйте меню на китайском"
        case .spanish: "Fotografía un menú chino"
        case .korean: "중국어 메뉴를 촬영하세요"
        case .german: "Chinesische Speisekarte fotografieren"
        }
    }

    static func introSubtitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Lio explains each dish, marks ones that may not suit you, and makes a card in Chinese to show staff."
        case .chinese: "Lio 会解释每道菜，标出可能不适合你的菜，再生成一张给服务员看的中文点单卡。"
        case .french: "Lio explique chaque plat, signale ceux qui peuvent ne pas vous convenir et crée une fiche en chinois pour le personnel."
        case .japanese: "Lio が各料理を説明し、合わない可能性がある品に印を付け、店員に見せる中国語の注文カードを作ります。"
        case .russian: "Lio объяснит каждое блюдо, отметит неподходящие варианты и подготовит карточку заказа на китайском для персонала."
        case .spanish: "Lio explica cada plato, señala los que podrían no convenirte y crea una tarjeta en chino para el personal."
        case .korean: "Lio가 각 요리를 설명하고 맞지 않을 수 있는 메뉴를 표시해, 직원에게 보여줄 중국어 주문 카드를 만듭니다."
        case .german: "Lio erklärt jedes Gericht, markiert ungeeignete Speisen und erstellt eine chinesische Bestellkarte fürs Personal."
        }
    }

    static func whatDoYouAvoid(_ language: LioLanguage) -> String {
        switch language {
        case .english: "What do you avoid?"
        case .chinese: "你有哪些忌口？"
        case .french: "Qu’évitez-vous ?"
        case .japanese: "避けたい食材は？"
        case .russian: "Что вы не едите?"
        case .spanish: "¿Qué evitas?"
        case .korean: "피해야 할 음식이 있나요?"
        case .german: "Worauf verzichtest du?"
        }
    }

    static func dietGroup(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Diet"
        case .chinese: "饮食"
        case .french: "Régime"
        case .japanese: "食事制限"
        case .russian: "Питание"
        case .spanish: "Dieta"
        case .korean: "식단"
        case .german: "Ernährung"
        }
    }

    static func allergiesGroup(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Allergies"
        case .chinese: "过敏"
        case .french: "Allergies"
        case .japanese: "アレルギー"
        case .russian: "Аллергии"
        case .spanish: "Alergias"
        case .korean: "알레르기"
        case .german: "Allergien"
        }
    }

    static func spicyMemoryNote(_ spicyMemory: String, language: LioLanguage) -> String {
        switch language {
        case .english: "No spicy food is ticked from your memory: \(spicyMemory)"
        case .chinese: "「不吃辣」来自「我的记忆」：\(spicyMemory)"
        case .french: "« Sans piment » est coché depuis votre mémoire : \(spicyMemory)"
        case .japanese: "記憶メモから「辛いものなし」を選択済み：\(spicyMemory)"
        case .russian: "«Без острого» отмечено из вашей памяти: \(spicyMemory)"
        case .spanish: "«Sin picante» se marcó desde tu memoria: \(spicyMemory)"
        case .korean: "저장된 기억을 바탕으로 「안 매운 음식」이 선택됨: \(spicyMemory)"
        case .german: "„Nicht scharf“ wurde aus deinen Erinnerungen übernommen: \(spicyMemory)"
        }
    }

    static func privacyNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "The menu photo is sent only to our authorised model service to read it, and is not kept. What you tick here stays on this phone."
        case .chinese: "菜单照片只发给已授权的模型服务识别，不保存；你勾选的忌口只在本机比对，不上传。"
        case .french: "La photo du menu est envoyée uniquement à notre service de modèle autorisé pour la lecture et n’est pas conservée. Vos choix restent sur ce téléphone."
        case .japanese: "メニュー写真は読み取りのためだけに認可済みモデルサービスへ送信され、保存されません。選択した条件はこの端末内にのみ留まります。"
        case .russian: "Фото меню отправляется только авторизованному сервису модели для распознавания и не сохраняется. Выбранные ограничения остаются на этом телефоне."
        case .spanish: "La foto del menú se envía solo al servicio de modelo autorizado para leerla y no se guarda. Lo que marcas queda en este teléfono."
        case .korean: "메뉴 사진은 인식을 위해서만 승인된 모델 서비스로 전송되며 저장되지 않습니다. 선택한 항목은 이 기기 안에만 남습니다."
        case .german: "Das Foto der Speisekarte wird nur zum Auslesen an unseren autorisierten Modelldienst gesendet und nicht gespeichert. Deine Auswahl bleibt auf diesem iPhone."
        }
    }

    static func keptTicksNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Diets and allergies you tick are also kept on this phone for your show cards."
        case .chinese: "勾选的饮食和过敏也会记在这台手机上，出示卡里会用到。"
        case .french: "Les régimes et allergies cochés sont aussi gardés sur ce téléphone pour vos fiches à montrer."
        case .japanese: "選択した食事条件やアレルギーは、提示カード用にもこの端末に保存されます。"
        case .russian: "Выбранные ограничения и аллергии также сохраняются на этом телефоне для карточек показа."
        case .spanish: "Las dietas y alergias marcadas también se guardan en este teléfono para tus tarjetas para mostrar."
        case .korean: "선택한 식단과 알레르기 정보는 제시 카드용으로 이 기기에 함께 저장됩니다."
        case .german: "Ausgewählte Ernährungsformen und Allergien werden auf diesem iPhone auch für deine Zeigekarten gespeichert."
        }
    }

    static func sampleNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Sample menu for testing — not your photo."
        case .chinese: "示例菜单，仅供测试，不是你拍的照片。"
        case .french: "Menu d’exemple pour test — ce n’est pas votre photo."
        case .japanese: "テスト用のサンプルメニューです（撮影した写真ではありません）。"
        case .russian: "Пример меню для теста — это не ваше фото."
        case .spanish: "Menú de ejemplo para pruebas: no es tu foto."
        case .korean: "테스트용 예시 메뉴입니다(촬영한 사진이 아닙니다)."
        case .german: "Beispiel-Speisekarte zum Testen – nicht dein Foto."
        }
    }

    static func truncatedNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "This menu is long: only the first part was read. Photograph the rest separately."
        case .chinese: "菜单较长，只识别了前一部分，其余可以分开再拍。"
        case .french: "Ce menu est long : seule la première partie a été lue. Photographiez la suite séparément."
        case .japanese: "長いメニューのため前半のみ読み取りました。残りは分けて撮影してください。"
        case .russian: "Меню длинное: распознана только первая часть. Сфотографируйте остальное отдельно."
        case .spanish: "Este menú es largo: solo se leyó la primera parte. Fotografía el resto por separado."
        case .korean: "메뉴가 길어 앞부분만 인식했습니다. 나머지는 나누어 촬영하세요."
        case .german: "Diese Speisekarte ist lang: Nur der erste Teil wurde gelesen. Fotografiere den Rest separat."
        }
    }

    static func dishCountSummary(_ count: Int, language: LioLanguage) -> String {
        let forms: LioPluralForms = switch language {
        case .english: LioPluralForms(other: "{count} dishes. Tap + to add to your order.")
        case .chinese: LioPluralForms(other: "识别到 {count} 道菜，点「+」加入点单。")
        case .french: LioPluralForms(one: "{count} plat. Touchez + pour l’ajouter.", other: "{count} plats. Touchez + pour ajouter.")
        case .japanese: LioPluralForms(other: "{count} 品あります。「+」で注文に追加します。")
        case .russian:
            LioPluralForms(
                one: "{count} блюдо. Нажмите +, чтобы добавить.",
                few: "{count} блюда. Нажмите +, чтобы добавить.",
                many: "{count} блюд. Нажмите +, чтобы добавить.",
                other: "{count} блюда. Нажмите +, чтобы добавить."
            )
        case .spanish: LioPluralForms(one: "{count} plato. Toca + para añadirlo.", other: "{count} platos. Toca + para añadir.")
        case .korean: LioPluralForms(other: "요리 {count}개. +를 눌러 주문에 담으세요.")
        case .german: LioPluralForms(one: "{count} Gericht. Tippe auf +, um es hinzuzufügen.", other: "{count} Gerichte. Tippe auf +, um sie hinzuzufügen.")
        }
        return LioLocalizer.interpolate(forms.resolve(count: count, for: language), arguments: ["count": "\(count)"])
    }

    static func resultsFooter(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Explanations describe how the dish is usually made. Kitchens differ: for allergies, always confirm with staff."
        case .chinese: "解释按常见做法写，各店做法不同；有过敏请务必向服务员确认。"
        case .french: "Les explications décrivent la recette habituelle. Chaque cuisine varie : en cas d’allergie, confirmez toujours auprès du personnel."
        case .japanese: "説明は一般的な作り方に基づいています。店によって異なるため、アレルギーは必ず店員にご確認ください。"
        case .russian: "Описания отражают обычный способ приготовления. В разных кухнях рецепты отличаются — при аллергии обязательно уточняйте у персонала."
        case .spanish: "Las explicaciones describen la preparación habitual. Cada cocina varía: si tienes alergias, confirma siempre con el personal."
        case .korean: "설명은 일반적인 조리법을 기준으로 합니다. 매장마다 다를 수 있으므로 알레르기는 반드시 직원에게 확인하세요."
        case .german: "Die Beschreibungen zeigen die übliche Zubereitung. Jede Küche kocht anders: Bei Allergien bitte immer beim Personal nachfragen."
        }
    }

    static func unreadableDish(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Unreadable dish"
        case .chinese: "看不清的菜"
        case .french: "Plat illisible"
        case .japanese: "判読できない料理"
        case .russian: "Неразборчивое блюдо"
        case .spanish: "Plato ilegible"
        case .korean: "판독할 수 없는 요리"
        case .german: "Unlesbares Gericht"
        }
    }

    static func mainIngredients(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Main ingredients"
        case .chinese: "主要食材"
        case .french: "Ingrédients principaux"
        case .japanese: "主な食材"
        case .russian: "Основные ингредиенты"
        case .spanish: "Ingredientes principales"
        case .korean: "주요 재료"
        case .german: "Hauptzutaten"
        }
    }

    static func method(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Method"
        case .chinese: "做法"
        case .french: "Cuisson"
        case .japanese: "調理法"
        case .russian: "Способ"
        case .spanish: "Preparación"
        case .korean: "조리법"
        case .german: "Zubereitung"
        }
    }

    static func portion(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Portion"
        case .chinese: "分量"
        case .french: "Portion"
        case .japanese: "量"
        case .russian: "Порция"
        case .spanish: "Ración"
        case .korean: "양"
        case .german: "Portion"
        }
    }

    static func colonSeparator(_ language: LioLanguage) -> String {
        switch language {
        case .chinese, .japanese: "："
        case .french: "\u{00A0}: "
        case .english, .russian, .spanish, .korean, .german: ": "
        }
    }

    static func spiceUnclear(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Spice level not clear"
        case .chinese: "辣度不确定"
        case .french: "Niveau de piment incertain"
        case .japanese: "辛さ不明"
        case .russian: "Острота неясна"
        case .spanish: "Picante no claro"
        case .korean: "맵기 불명확"
        case .german: "Schärfegrad unklar"
        }
    }

    static func removeOne(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Remove one"
        case .chinese: "减一份"
        case .french: "Retirer une portion"
        case .japanese: "1つ減らす"
        case .russian: "Убрать одну"
        case .spanish: "Quitar una"
        case .korean: "하나 빼기"
        case .german: "Eins entfernen"
        }
    }

    static func addOne(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Add one"
        case .chinese: "加一份"
        case .french: "Ajouter une portion"
        case .japanese: "1つ追加"
        case .russian: "Добавить одну"
        case .spanish: "Añadir una"
        case .korean: "하나 추가"
        case .german: "Eins hinzufügen"
        }
    }

    static func showStaff(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Show staff"
        case .chinese: "给服务员看"
        case .french: "Montrer au serveur"
        case .japanese: "店員に見せる"
        case .russian: "Показать персоналу"
        case .spanish: "Mostrar al personal"
        case .korean: "직원에게 보여주기"
        case .german: "Personal zeigen"
        }
    }

    static func addNoteForStaff(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Add a note for staff"
        case .chinese: "加备注"
        case .french: "Ajouter une note"
        case .japanese: "メモを追加"
        case .russian: "Добавить заметку"
        case .spanish: "Añadir una nota"
        case .korean: "요청 사항 추가"
        case .german: "Hinweis fürs Personal"
        }
    }

    static func cardTravellerGreeting(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Hello, I'd like to order:"
        case .chinese: "Hello, I'd like to order:"
        case .french: "Bonjour, je souhaite commander :"
        case .japanese: "こんにちは、こちらを注文したいです："
        case .russian: "Здравствуйте, я хочу заказать:"
        case .spanish: "Hola, quisiera pedir:"
        case .korean: "안녕하세요, 아래 메뉴를 주문하고 싶습니다:"
        case .german: "Hallo, ich möchte Folgendes bestellen:"
        }
    }

    static func dietaryNeed(_ need: LioDietaryNeed, _ language: LioLanguage) -> String {
        if language == .english || language == .chinese {
            return need.text(language)
        }
        switch need {
        case .noSpicy:
            return switch language {
            case .french: "Sans piment"
            case .japanese: "辛いものなし"
            case .russian: "Без острого"
            case .spanish: "Sin picante"
            case .korean: "안 매운 음식"
            case .german: "Nicht scharf"
            default: need.text(.english)
            }
        case .halal:
            return switch language {
            case .french: "Halal"
            case .japanese: "ハラール"
            case .russian: "Халяль"
            case .spanish: "Halal"
            case .korean: "할랄"
            case .german: "Halal"
            default: need.text(.english)
            }
        case .vegetarian:
            return switch language {
            case .french: "Végétarien"
            case .japanese: "ベジタリアン"
            case .russian: "Вегетарианское"
            case .spanish: "Vegetariano"
            case .korean: "채식"
            case .german: "Vegetarisch"
            default: need.text(.english)
            }
        case .noPork:
            return switch language {
            case .french: "Sans porc"
            case .japanese: "豚肉なし"
            case .russian: "Без свинины"
            case .spanish: "Sin cerdo"
            case .korean: "돼지고기 제외"
            case .german: "Kein Schweinefleisch"
            default: need.text(.english)
            }
        case .noBeef:
            return switch language {
            case .french: "Sans bœuf"
            case .japanese: "牛肉なし"
            case .russian: "Без говядины"
            case .spanish: "Sin ternera"
            case .korean: "소고기 제외"
            case .german: "Kein Rindfleisch"
            default: need.text(.english)
            }
        case .noAlcohol:
            return switch language {
            case .french: "Sans alcool"
            case .japanese: "アルコールなし"
            case .russian: "Без алкоголя"
            case .spanish: "Sin alcohol"
            case .korean: "술 제외"
            case .german: "Kein Alkohol"
            default: need.text(.english)
            }
        case .noCoriander:
            return switch language {
            case .french: "Sans coriandre"
            case .japanese: "パクチーなし"
            case .russian: "Без кинзы"
            case .spanish: "Sin cilantro"
            case .korean: "고수 제외"
            case .german: "Kein Koriander"
            default: need.text(.english)
            }
        case .peanut, .treeNut, .shellfish, .fish, .egg, .dairy, .gluten, .soy, .sesame:
            let item = allergen(need, language)
            return switch language {
            case .french: "Allergie : \(item)"
            case .japanese: "\(item)アレルギー"
            case .russian: "Аллергия: \(item)"
            case .spanish: "Alergia: \(item)"
            case .korean: "\(item) 알레르기"
            case .german: "Allergie: \(item)"
            default: need.text(.english)
            }
        }
    }

    static func allergen(_ need: LioDietaryNeed, _ language: LioLanguage) -> String {
        if language == .english || language == .chinese {
            return need.allergen(language)
        }
        switch need {
        case .peanut:
            return switch language {
            case .french: "arachide"
            case .japanese: "ピーナッツ"
            case .russian: "арахис"
            case .spanish: "cacahuete"
            case .korean: "땅콩"
            case .german: "Erdnüsse"
            default: need.allergen(.english)
            }
        case .treeNut:
            return switch language {
            case .french: "fruits à coque"
            case .japanese: "ナッツ類"
            case .russian: "орехи"
            case .spanish: "frutos secos"
            case .korean: "견과류"
            case .german: "Schalenfrüchte"
            default: need.allergen(.english)
            }
        case .shellfish:
            return switch language {
            case .french: "crustacés et coquillages"
            case .japanese: "甲殻類・貝類"
            case .russian: "моллюски и ракообразные"
            case .spanish: "marisco"
            case .korean: "갑각류·조개류"
            case .german: "Krusten- und Schalentiere"
            default: need.allergen(.english)
            }
        case .fish:
            return switch language {
            case .french: "poisson"
            case .japanese: "魚"
            case .russian: "рыба"
            case .spanish: "pescado"
            case .korean: "생선"
            case .german: "Fisch"
            default: need.allergen(.english)
            }
        case .egg:
            return switch language {
            case .french: "œuf"
            case .japanese: "卵"
            case .russian: "яйцо"
            case .spanish: "huevo"
            case .korean: "달걀"
            case .german: "Ei"
            default: need.allergen(.english)
            }
        case .dairy:
            return switch language {
            case .french: "produits laitiers"
            case .japanese: "乳製品"
            case .russian: "молочные продукты"
            case .spanish: "lácteos"
            case .korean: "유제품"
            case .german: "Milchprodukte"
            default: need.allergen(.english)
            }
        case .gluten:
            return switch language {
            case .french: "gluten"
            case .japanese: "グルテン"
            case .russian: "глютен"
            case .spanish: "gluten"
            case .korean: "글루텐"
            case .german: "Gluten"
            default: need.allergen(.english)
            }
        case .soy:
            return switch language {
            case .french: "soja"
            case .japanese: "大豆"
            case .russian: "соя"
            case .spanish: "soja"
            case .korean: "대두"
            case .german: "Soja"
            default: need.allergen(.english)
            }
        case .sesame:
            return switch language {
            case .french: "sésame"
            case .japanese: "ごま"
            case .russian: "кунжут"
            case .spanish: "sésamo"
            case .korean: "참깨"
            case .german: "Sesam"
            default: need.allergen(.english)
            }
        default:
            return dietaryNeed(need, language)
        }
    }

    static func staffSentence(for need: LioDietaryNeed, language: LioLanguage) -> String {
        switch language {
        case .chinese: return need.staffSentenceZH
        case .english: return need.staffSentenceEN
        case .french, .japanese, .russian, .spanish, .korean, .german:
            switch need {
            case .noSpicy:
                return switch language {
                case .french: "Sans piment, s’il vous plaît."
                case .japanese: "唐辛子を入れないでください。"
                case .russian: "Пожалуйста, без перца чили."
                case .spanish: "Sin chile ni picante, por favor."
                case .korean: "고추는 넣지 말아 주세요."
                case .german: "Bitte ohne Chili."
                default: need.staffSentenceEN
                }
            case .halal:
                return switch language {
                case .french: "Je mange uniquement halal : sans porc, saindoux ni alcool, s’il vous plaît."
                case .japanese: "ハラールのみ食べます。豚肉・ラード・アルコールは使わないでください。"
                case .russian: "Я ем только халяль: пожалуйста, без свинины, свиного жира и алкоголя."
                case .spanish: "Solo como halal: sin cerdo, manteca ni alcohol, por favor."
                case .korean: "할랄 음식만 먹습니다. 돼지고기, 라드, 술은 빼 주세요."
                case .german: "Ich esse nur halal: bitte ohne Schweinefleisch, Schmalz und Alkohol."
                default: need.staffSentenceEN
                }
            case .vegetarian:
                return switch language {
                case .french: "Je suis végétarien : sans viande, poisson, fruits de mer, bouillon de viande ni saindoux, s’il vous plaît."
                case .japanese: "ベジタリアンです。肉・魚・魚介類・肉だし・ラードは使わないでください。"
                case .russian: "Я вегетарианец: без мяса, рыбы, морепродуктов, мясного бульона и свиного жира, пожалуйста."
                case .spanish: "Soy vegetariano: sin carne, pescado, marisco, caldo de carne ni manteca, por favor."
                case .korean: "채식주의자입니다. 고기, 생선, 해산물, 고기 육수, 라드는 빼 주세요."
                case .german: "Ich esse vegetarisch: bitte ohne Fleisch, Fisch, Meeresfrüchte, Fleischbrühe und Schmalz."
                default: need.staffSentenceEN
                }
            case .noPork:
                return switch language {
                case .french: "Je ne mange pas de porc."
                case .japanese: "豚肉は食べません。"
                case .russian: "Я не ем свинину."
                case .spanish: "No como cerdo."
                case .korean: "돼지고기는 먹지 않습니다."
                case .german: "Ich esse kein Schweinefleisch."
                default: need.staffSentenceEN
                }
            case .noBeef:
                return switch language {
                case .french: "Je ne mange pas de bœuf."
                case .japanese: "牛肉は食べません。"
                case .russian: "Я не ем говядину."
                case .spanish: "No como ternera."
                case .korean: "소고기는 먹지 않습니다."
                case .german: "Ich esse kein Rindfleisch."
                default: need.staffSentenceEN
                }
            case .noAlcohol:
                return switch language {
                case .french: "Sans alcool dans le plat, s’il vous plaît."
                case .japanese: "料理にアルコールを入れないでください。"
                case .russian: "Пожалуйста, без алкоголя в блюде."
                case .spanish: "Sin alcohol en la comida, por favor."
                case .korean: "음식에 술을 넣지 말아 주세요."
                case .german: "Bitte ohne Alkohol im Gericht."
                default: need.staffSentenceEN
                }
            case .noCoriander:
                return switch language {
                case .french: "Sans coriandre, s’il vous plaît."
                case .japanese: "パクチーを入れないでください。"
                case .russian: "Без кинзы, пожалуйста."
                case .spanish: "Sin cilantro, por favor."
                case .korean: "고수는 빼 주세요."
                case .german: "Bitte ohne Koriander."
                default: need.staffSentenceEN
                }
            case .peanut, .treeNut, .shellfish, .fish, .egg, .dairy, .gluten, .soy, .sesame:
                let item = allergenWithExamples(need, language)
                return switch language {
                case .french:
                    "Une personne à notre table est allergique à : \(item). Veuillez l’exclure (assaisonnements, sauces et bouillons compris) et ne pas utiliser de wok ni d’huile partagés. En cas de doute, dites-le-nous."
                case .japanese:
                    "同席者に\(item)のアレルギーがあります。調味料・ソース・だしを含め使用せず、鍋や油の共用も避けてください。不明な場合はお知らせください。"
                case .russian:
                    "У кого-то за нашим столом аллергия на: \(item). Пожалуйста, исключите этот продукт (включая приправы, соусы и бульон) и не используйте общий вок или масло. Если не уверены, сообщите нам."
                case .spanish:
                    "Alguien en nuestra mesa es alérgico a: \(item). Por favor, exclúyelo (incluidos condimentos, salsas y caldo) y no uses wok ni aceite compartidos. Si tienes dudas, avísanos."
                case .korean:
                    "우리 테이블에 \(item) 알레르기가 있는 사람이 있습니다. 양념, 소스, 육수를 포함해 빼 주시고 같은 팬이나 기름도 사용하지 말아 주세요. 확실하지 않으면 알려 주세요."
                case .german:
                    "Jemand an unserem Tisch hat eine Allergie gegen \(item). Bitte vollständig weglassen (einschließlich Gewürzen, Saucen und Brühe) und keinen gemeinsamen Wok und kein gemeinsames Öl verwenden. Im Zweifel bitte Bescheid sagen."
                default: need.staffSentenceEN
                }
            }
        }
    }

    private static func allergenWithExamples(_ need: LioDietaryNeed, _ language: LioLanguage) -> String {
        switch need {
        case .gluten:
            return switch language {
            case .french: "blé / gluten (farine, nouilles, sauce soja…)"
            case .japanese: "小麦・グルテン（小麦粉・麺・醤油など）"
            case .russian: "пшеница / глютен (мука, лапша, соевый соус…)"
            case .spanish: "trigo / gluten (harina, fideos, salsa de soja…)"
            case .korean: "밀/글루텐(밀가루, 면, 간장 등)"
            case .german: "Weizen / Gluten (Mehl, Nudeln, Sojasauce…)"
            default: allergen(need, language)
            }
        case .treeNut:
            return switch language {
            case .french: "fruits à coque (noix, amandes, cajou…)"
            case .japanese: "ナッツ類（くるみ・アーモンド・カシューなど）"
            case .russian: "орехи (грецкие, миндаль, кешью…)"
            case .spanish: "frutos secos (nueces, almendras, anacardos…)"
            case .korean: "견과류(호두, 아몬드, 캐슈넛 등)"
            case .german: "Schalenfrüchte (Walnüsse, Mandeln, Cashews…)"
            default: allergen(need, language)
            }
        default:
            return allergen(need, language)
        }
    }
}
