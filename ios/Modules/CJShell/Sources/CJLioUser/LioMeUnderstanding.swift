import Foundation
import Observation

/// The rebuilt "Me" page with "What Lio knows about you" (#2672), behind `G2CMeUnderstandingEnabled` (off unless the
/// build says YES). With the flag off, or where the host gives the page nothing to show, Me stays as it was.
enum LioMeUnderstandingFeature {
    static let infoKey = "G2CMeUnderstandingEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-me-understanding-preview")
        #else
        return false
        #endif
    }
}

/// The traveller's profile as `b101-me-onboarding-plan.md` §2.2 names its fields. Only what Me shows.
public struct LioMeProfile: Equatable, Sendable {
    public var preferredName: String?
    /// `YYYY-MM`.
    public var birthYearMonth: String?
    public var helpWith: [String]
    public var needs: [String]
    public var needsOther: String?
    public var updatedAt: Date?
    /// Local only. An open editor or confirmation cannot submit to a replacement account.
    fileprivate var editingSession: UUID?

    public init(preferredName: String? = nil, birthYearMonth: String? = nil, helpWith: [String] = [],
                needs: [String] = [], needsOther: String? = nil, updatedAt: Date? = nil) {
        self.preferredName = preferredName
        self.birthYearMonth = birthYearMonth
        self.helpWith = helpWith
        self.needs = needs
        self.needsOther = needsOther
        self.updatedAt = updatedAt
    }
}

/// Where Me reads and changes the profile. A seam: the host supplies it once `/v4/me/profile` exists; without one
/// the page shows no profile rows and offers no name editing. Both closures throw when the service did not answer.
public struct LioMeProfileSource: Sendable {
    /// The account this source reads for. What was read for another one is not shown.
    let owner: LioProfileSetupClient.Owner?
    let load: @MainActor @Sendable () async throws -> LioMeProfile
    /// Saves the change from what the page showed to what it should show, and returns the profile as the service kept it.
    let save: @MainActor @Sendable (_ shown: LioMeProfile, _ wanted: LioMeProfile) async throws -> LioMeProfile
    var readMemoryUpdate: (@MainActor @Sendable () async throws -> Date?)?
    /// Saves several changes made together on the edit page; nil where the source cannot, and then `save` is used.
    var edit: (@MainActor @Sendable (_ shown: LioMeProfile, _ wanted: LioMeProfile) async throws -> LioMeProfile)?

    public init(load: @escaping @MainActor @Sendable () async throws -> LioMeProfile,
                save: @escaping @MainActor @Sendable (LioMeProfile) async throws -> LioMeProfile) {
        self.init(owner: nil, load: load) { try await save($1) }
    }

    init(owner: LioProfileSetupClient.Owner?, load: @escaping @MainActor @Sendable () async throws -> LioMeProfile,
         save: @escaping @MainActor @Sendable (LioMeProfile, LioMeProfile) async throws -> LioMeProfile) {
        self.owner = owner
        self.load = load
        self.save = save
    }
}

/// One saved memory as the card shows it. The text is the service's, unchanged.
public struct LioUnderstandingMemoryItem: Identifiable, Equatable, Sendable {
    public let id: String
    public let text: String
    public let category: String
    public let recordedAt: Date
    /// Saved but not used by Lio right now.
    public let deactivated: Bool
    /// Only the host can establish subject and scope. Unknown provenance stays in management.
    public let personalLongTerm: Bool
    /// When it was saved and where it came from, in the memory page's words.
    public let source: String

    public init(id: String, text: String, category: String, recordedAt: Date, deactivated: Bool, source: String = "",
                personalLongTerm: Bool = false) {
        self.personalLongTerm = personalLongTerm
        self.id = id
        self.source = source
        self.text = text
        self.category = category
        self.recordedAt = recordedAt
        self.deactivated = deactivated
    }
}

public enum LioUnderstandingMemoryState: Equatable, Sendable {
    case loading
    case failed
    /// `complete` is false while the service has more memories than were read.
    case loaded([LioUnderstandingMemoryItem], complete: Bool)

    /// Without a controller no read confirmed that the account has no memories.
    @MainActor static func forCard(_ controller: (any LioUnderstandingMemoryControlling)?) -> Self {
        controller?.state ?? .failed
    }

    public var items: [LioUnderstandingMemoryItem] {
        if case .loaded(let items, _) = self { return items }
        return []
    }
}

public enum LioUnderstandingClearResult: Equatable, Sendable {
    case cleared
    /// No deletion started or all submitted deletions were confirmed. The list still needs a complete read.
    case awaitingList
    /// Deleting stopped before the end; `remaining` memories were not confirmed as deleted (nil: the count is unknown).
    case stopped(remaining: Int?)
}

/// What the card asks of the account's saved memories. The host implements it on the existing memory host, so
/// reading and deleting go through the same checks as the memory page.
@MainActor public protocol LioUnderstandingMemoryControlling: AnyObject {
    var state: LioUnderstandingMemoryState { get }
    /// Opaque identities for correlating the original deletion with a later read of its receipt.
    var interruptedClearAction: Data? { get }
    var confirmedDeletionAction: Data? { get }
    /// Retire only the interrupted action whose current online receipt matches the card.
    func settleClear(_ action: Data) -> Bool
    /// Reads the saved memories. Called when the card comes on screen.
    func appear() async
    /// Gives up the read. Called when the card leaves the screen or another memory page takes over.
    func disappear()
    /// Prepares deleting one memory through the existing confirmation page; false when it cannot be opened now.
    func prepareDeletion(of id: String) async -> Bool
    /// Deletes every saved memory, one by one through the existing deletion, stopping at the first unconfirmed one.
    func clearAll() async -> LioUnderstandingClearResult
}

public extension LioUnderstandingMemoryControlling {
    var interruptedClearAction: Data? { nil }
    var confirmedDeletionAction: Data? { nil }
    func settleClear(_ action: Data) -> Bool { interruptedClearAction == nil && confirmedDeletionAction == action }
}

/// Eight-language text bundle used across Me understanding and settings rows.
struct LioMeText: Equatable, Sendable {
    let en: String
    let zh: String
    let fr: String
    let ja: String
    let ru: String
    let es: String
    let ko: String
    let de: String

    init(_ en: String, _ zh: String, fr: String, ja: String, ru: String, es: String, ko: String, de: String? = nil) {
        self.en = en
        self.zh = zh
        self.fr = fr
        self.ja = ja
        self.ru = ru
        self.es = es
        self.ko = ko
        self.de = de ?? LioMeGermanCatalog.german(for: en)
    }

    func value(_ l: LioLanguage) -> String {
        switch l {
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

/// The words for the fixed profile codes. A code this build does not know is not shown.
enum LioMeProfileCodes {
    static func helpWith(_ code: String, _ l: LioLanguage) -> String? {
        switch code {
        case "plan_trip":
            switch l {
            case .english: "planning trips"
            case .chinese: "规划行程"
            case .french: "la planification de voyages"
            case .japanese: "旅行プランの作成"
            case .russian: "планирование поездок"
            case .spanish: "planificar viajes"
            case .korean: "여행 일정 계획"
            case .german: "Reiseplanung"
            }
        case "translate":
            switch l {
            case .english: "translation"
            case .chinese: "翻译沟通"
            case .french: "la traduction"
            case .japanese: "翻訳とコミュニケーション"
            case .russian: "перевод и общение"
            case .spanish: "traducción"
            case .korean: "번역과 소통"
            case .german: "Übersetzung"
            }
        case "pay_transport":
            switch l {
            case .english: "payments and transport"
            case .chinese: "支付与交通"
            case .french: "les paiements et transports"
            case .japanese: "支払いと移動"
            case .russian: "оплату и транспорт"
            case .spanish: "pagos y transporte"
            case .korean: "결제와 교통"
            case .german: "Bezahlen und Nahverkehr"
            }
        case "food":
            switch l {
            case .english: "food recommendations"
            case .chinese: "吃喝推荐"
            case .french: "les recommandations de repas"
            case .japanese: "食事のおすすめ"
            case .russian: "рекомендации по еде"
            case .spanish: "recomendaciones de comida"
            case .korean: "맛집 추천"
            case .german: "Essensempfehlungen"
            }
        case "emergency":
            switch l {
            case .english: "emergency help"
            case .chinese: "应急求助"
            case .french: "l’aide d’urgence"
            case .japanese: "緊急時のサポート"
            case .russian: "экстренную помощь"
            case .spanish: "ayuda de emergencia"
            case .korean: "긴급 도움"
            case .german: "Notfallhilfe"
            }
        default: nil
        }
    }

    static func need(_ code: String, _ l: LioLanguage) -> String? {
        switch code {
        case "vegetarian":
            switch l {
            case .english: "Vegetarian"
            case .chinese: "素食"
            case .french: "Végétarien"
            case .japanese: "ベジタリアン"
            case .russian: "Вегетарианское питание"
            case .spanish: "Vegetariano"
            case .korean: "채식"
            case .german: "Vegetarisch"
            }
        case "halal":
            switch l {
            case .english: "Halal"
            case .chinese: "清真"
            case .french: "Halal"
            case .japanese: "ハラール"
            case .russian: "Халяль"
            case .spanish: "Halal"
            case .korean: "할랄"
            case .german: "Halal"
            }
        case "allergy":
            switch l {
            case .english: "Allergies"
            case .chinese: "过敏"
            case .french: "Allergies"
            case .japanese: "アレルギー"
            case .russian: "Аллергии"
            case .spanish: "Alergias"
            case .korean: "알레르기"
            case .german: "Allergien"
            }
        case "reduced_mobility":
            switch l {
            case .english: "Limited mobility"
            case .chinese: "行动不便"
            case .french: "Mobilité réduite"
            case .japanese: "移動に配慮が必要"
            case .russian: "Ограниченная мобильность"
            case .spanish: "Movilidad reducida"
            case .korean: "거동이 불편함"
            case .german: "Eingeschränkte Mobilität"
            }
        case "with_children":
            switch l {
            case .english: "Travelling with children"
            case .chinese: "带小孩"
            case .french: "Voyage avec des enfants"
            case .japanese: "子ども連れ"
            case .russian: "Поездка с детьми"
            case .spanish: "Viaje con niños"
            case .korean: "아이와 동행"
            case .german: "Reisen mit Kindern"
            }
        case "with_seniors":
            switch l {
            case .english: "Travelling with older people"
            case .chinese: "带老人"
            case .french: "Voyage avec des seniors"
            case .japanese: "高齢者と同行"
            case .russian: "Поездка с пожилыми"
            case .spanish: "Viaje con personas mayores"
            case .korean: "어르신과 동행"
            case .german: "Reisen mit Senioren"
            }
        default: nil
        }
    }

    /// Needs about who travels and how; the rest (and the free text) sit under food and health.
    static let travelNeeds: Set<String> = ["reduced_mobility", "with_children", "with_seniors"]
}

/// One row of the card. `memoryID` is set for saved memories, `field` for profile rows.
struct LioUnderstandingRow: Identifiable, Equatable {
    enum Field: Equatable {
        case name, birth
        case helpWith(String)
        case need(String)
        case needsOther
    }

    let id: String
    let text: String
    var field: Field?
    var memoryID: String?
    var deactivated = false
    var source: String?
}

struct LioUnderstandingGroup: Identifiable, Equatable {
    enum Kind: String {
        case basics, help, health, travel, preferences

        func titles() -> (en: String, zh: String) {
            let copy = localizedCopy()
            return (copy.en, copy.zh)
        }

        func localizedCopy() -> LioMeText {
            switch self {
            case .basics:
                LioMeText("Basics", "基本信息", fr: "Informations de base", ja: "基本情報",
                          ru: "Основное", es: "Datos básicos", ko: "기본 정보")
            case .help:
                LioMeText("What you most often need help with", "你最常需要的帮助",
                          fr: "Ce pour quoi vous demandez le plus souvent de l’aide",
                          ja: "よく手伝ってほしいこと",
                          ru: "В чём вам чаще всего нужна помощь",
                          es: "En qué sueles necesitar más ayuda",
                          ko: "가장 자주 도움이 필요한 항목")
            case .health:
                LioMeText("Food and health", "饮食与健康需求", fr: "Alimentation et santé",
                          ja: "食事と健康", ru: "Питание и здоровье", es: "Alimentación y salud",
                          ko: "식단 및 건강")
            case .travel:
                LioMeText("Travel and companions", "出行与同行人", fr: "Voyage et accompagnants",
                          ja: "移動と同伴者", ru: "Поездка и попутчики", es: "Viaje y acompañantes",
                          ko: "여행 및 동행인")
            case .preferences:
                LioMeText("Preferences and habits", "偏好与习惯", fr: "Préférences et habitudes",
                          ja: "好みと習慣", ru: "Предпочтения и привычки", es: "Preferencias y hábitos",
                          ko: "선호 및 습관")
            }
        }
    }

    let kind: Kind
    let rows: [LioUnderstandingRow]
    var id: String { kind.rawValue }
}

/// Whether Lio's answers use what the traveller filled in. One state today; the words come from the state, so #3376
/// can add others.
enum LioProfileAnswerUse: Equatable, Sendable {
    case notUsed

    func note(_ l: LioLanguage) -> String {
        switch self {
        case .notUsed:
            switch l {
            case .english: "What you filled in above is only saved in your account. Lio doesn’t use it when answering."
            case .chinese: "上面「你填的」这些只保存在你的账号里，Lio 回答时不会用到。"
            case .french: "Les informations renseignées ci-dessus sont enregistrées uniquement dans votre compte. Lio ne les utilise pas pour répondre."
            case .japanese: "上の入力内容はアカウントに保存されるだけで、Lio の回答には使われません。"
            case .russian: "Указанные выше сведения хранятся только в вашем аккаунте. Lio не использует их в ответах."
            case .spanish: "Lo que completaste arriba solo se guarda en tu cuenta. Lio no lo usa al responder."
            case .korean: "위에서 입력한 내용은 계정에만 저장되며 Lio가 답변할 때 사용하지 않습니다."
            case .german: "Deine Angaben oben werden nur in deinem Konto gespeichert. Lio nutzt sie nicht für Antworten."
            }
        }
    }
}

/// One line of the card (#3375), top to bottom.
enum LioMeCardItem: Identifiable, Equatable {
    enum Part: String {
        case filledIn, remembers

        func titles() -> (en: String, zh: String) {
            let copy = localizedCopy()
            return (copy.en, copy.zh)
        }

        func localizedCopy() -> LioMeText {
            switch self {
            case .filledIn:
                LioMeText("What you filled in", "你填的", fr: "Ce que vous avez renseigné",
                          ja: "入力した内容", ru: "Что вы указали", es: "Lo que completaste",
                          ko: "내가 입력한 정보")
            case .remembers:
                LioMeText("What Lio remembers", "Lio 记住的", fr: "Ce que Lio retient",
                          ja: "Lio が覚えていること", ru: "Что помнит Lio", es: "Lo que recuerda Lio",
                          ko: "Lio가 기억하는 내용")
            }
        }
    }

    case part(Part)
    case group(LioUnderstandingGroup.Kind)
    case row(LioUnderstandingRow)
    case answerUse(LioProfileAnswerUse)
    case loading, failed, empty

    /// The service distinguishes canonically equivalent memory IDs by their exact UTF-8 bytes.
    var id: Data { Data(key.utf8) }

    private var key: String {
        switch self {
        case .part(let part): "part.\(part.rawValue)"
        case .group(let kind): "group.\(kind.rawValue)"
        case .row(let row): row.id
        case .answerUse: "answer-use"
        case .loading: "loading"
        case .failed: "failed"
        case .empty: "empty"
        }
    }
}

/// Builds the card from the profile and the saved memories. Pure: nothing is fetched, stored or sent to a model.
enum LioMeUnderstanding {
    static func groups(profile: LioMeProfile?, memories: [LioUnderstandingMemoryItem],
                       language l: LioLanguage) -> [LioUnderstandingGroup] {
        var basics: [LioUnderstandingRow] = [], help: [LioUnderstandingRow] = []
        var health: [LioUnderstandingRow] = [], travel: [LioUnderstandingRow] = []
        if let profile {
            if let name = nonBlank(profile.preferredName) {
                let text = switch l {
                case .english: "Name: \(name)"
                case .chinese: "称呼：\(name)"
                case .french: "Nom : \(name)"
                case .japanese: "呼び名：\(name)"
                case .russian: "Имя: \(name)"
                case .spanish: "Nombre: \(name)"
                case .korean: "호칭: \(name)"
                case .german: "Name: \(name)"
                }
                basics.append(.init(id: "profile.name", text: text, field: .name))
            }
            if let month = profile.birthYearMonth.flatMap({ birthText($0, l) }) {
                let text = switch l {
                case .english: "Born: \(month)"
                case .chinese: "出生年月：\(month)"
                case .french: "Naissance : \(month)"
                case .japanese: "生年月：\(month)"
                case .russian: "Дата рождения: \(month)"
                case .spanish: "Nacimiento: \(month)"
                case .korean: "출생 연월: \(month)"
                case .german: "Geboren: \(month)"
                }
                basics.append(.init(id: "profile.birth", text: text, field: .birth))
            }
            for code in profile.helpWith {
                guard let text = LioMeProfileCodes.helpWith(code, l) else { continue }
                help.append(.init(id: "profile.help.\(code)", text: capitalizedFirst(text), field: .helpWith(code)))
            }
            for code in profile.needs {
                guard let text = LioMeProfileCodes.need(code, l) else { continue }
                let row = LioUnderstandingRow(id: "profile.need.\(code)", text: text, field: .need(code))
                if LioMeProfileCodes.travelNeeds.contains(code) { travel.append(row) } else { health.append(row) }
            }
            if let other = nonBlank(profile.needsOther) {
                health.append(.init(id: "profile.need.other", text: other, field: .needsOther))
            } else if profile.needs.contains("other") {
                // Ticked without any words: it is stored with a consent record, so it must be here to delete.
                let otherText = switch l {
                case .english: "Something else"
                case .chinese: "其他"
                case .french: "Autre"
                case .japanese: "その他"
                case .russian: "Другое"
                case .spanish: "Otro"
                case .korean: "기타"
                case .german: "Etwas anderes"
                }
                health.append(.init(id: "profile.need.other", text: otherText, field: .needsOther))
            }
        }
        let preferences = memories.map {
            LioUnderstandingRow(id: "memory.\($0.id)", text: $0.text, memoryID: $0.id, deactivated: $0.deactivated,
                                source: $0.source.isEmpty ? nil : $0.source)
        }
        let all: [(LioUnderstandingGroup.Kind, [LioUnderstandingRow])] = [
            (.basics, basics), (.help, help), (.health, health), (.travel, travel), (.preferences, preferences),
        ]
        return all.compactMap { kind, rows in rows.isEmpty ? nil : LioUnderstandingGroup(kind: kind, rows: rows) }
    }

    /// What the card shows under its title: the profile's groups with the line that is about them only, then the saved
    /// memories or why there are none to show.
    static func card(profile: LioMeProfile?, memory: LioUnderstandingMemoryState,
                     language: LioLanguage) -> [LioMeCardItem] {
        var items: [LioMeCardItem] = []
        let filledIn = groups(profile: profile, memories: [], language: language)
        if !filledIn.isEmpty {
            items.append(.part(.filledIn))
            for group in filledIn {
                items.append(.group(group.kind))
                items += group.rows.map(LioMeCardItem.row)
            }
            items.append(.answerUse(.notUsed))
        }
        items.append(.part(.remembers))
        let remembered = groups(profile: nil, memories: memory.items, language: language).flatMap(\.rows)
        items += remembered.map(LioMeCardItem.row)
        switch memory {
        case .loading:
            if remembered.isEmpty { items.append(.loading) }
        case .failed:
            items.append(.failed)
        case .loaded(_, let complete):
            if remembered.isEmpty { items.append(complete ? .empty : .loading) }
        }
        return items
    }

    /// Whether a profile row draws its delete button: every one, while the profile can be changed. It says nothing
    /// about saved memories, whose button depends on whether the host can open their deletion.
    static func showsDeleteButton(_ row: LioUnderstandingRow, editable: Bool) -> Bool {
        editable && row.field != nil && row.memoryID == nil
    }

    /// Removes what one profile row stands for.
    static func removing(_ field: LioUnderstandingRow.Field, from profile: LioMeProfile) -> LioMeProfile {
        var next = profile
        switch field {
        case .name: next.preferredName = nil
        case .birth: next.birthYearMonth = nil
        case .helpWith(let code): next.helpWith.removeAll { $0 == code }
        case .need(let code): next.needs.removeAll { $0 == code }
        case .needsOther:
            next.needs.removeAll { $0 == "other" }
            next.needsOther = nil
        }
        return next
    }

    @MainActor static func canSummarize(_ consent: LioConsent?) -> Bool {
        consent?.memoryChoice == .granted && consent?.memoryUnsynced == nil
    }

    /// Read-only projection. Keep the original words of each preference, including negations.
    static func paragraphs(profile: LioMeProfile?, memories: [LioUnderstandingMemoryItem],
                           language l: LioLanguage, now: Date = .now) -> [String] {
        var result = [String]()
        if let profile {
            let name = profile.preferredName.flatMap(validName)
            let age = profile.birthYearMonth.flatMap { approximateAge($0, now: now) }
            switch (name, age) {
            case let (name?, age?):
                result.append(nameAndAgeSentence(name: name, age: age, l))
            case let (name?, nil):
                let line = switch l {
                case .english: "Your name is \(name)."
                case .chinese: "你叫\(name)。"
                case .french: "Vous vous appelez \(name)."
                case .japanese: "お名前は\(name)さんです。"
                case .russian: "Вас зовут \(name)."
                case .spanish: "Te llamas \(name)."
                case .korean: "이름은 \(name)님입니다."
                case .german: "Du heißt \(name)."
                }
                result.append(line)
            case let (nil, age?):
                result.append(ageSentence(age: age, l))
            case (nil, nil): break
            }
            let needs = profile.needs.compactMap { code -> String? in
                switch LioProfileNeed(rawValue: code) {
                case .vegetarian:
                    switch l {
                    case .english: "You prefer vegetarian meals."
                    case .chinese: "你吃素。"
                    case .french: "Vous préférez les repas végétariens."
                    case .japanese: "ベジタリアンの食事を好みます。"
                    case .russian: "Вы предпочитаете вегетарианскую еду."
                    case .spanish: "Prefieres comida vegetariana."
                    case .korean: "채식을 선호합니다."
                    case .german: "Du bevorzugst vegetarisches Essen."
                    }
                case .halal:
                    switch l {
                    case .english: "You prefer halal meals."
                    case .chinese: "你需要清真餐食。"
                    case .french: "Vous préférez les repas halal."
                    case .japanese: "ハラールの食事を好みます。"
                    case .russian: "Вы предпочитаете халяльную еду."
                    case .spanish: "Prefieres comida halal."
                    case .korean: "할랄 식사를 선호합니다."
                    case .german: "Du bevorzugst Halal-Gerichte."
                    }
                case .allergy:
                    switch l {
                    case .english: "You’ve noted an allergy."
                    case .chinese: "你提到有过敏情况。"
                    case .french: "Vous avez signalé une allergie."
                    case .japanese: "アレルギーがあると記載しています。"
                    case .russian: "Вы отметили наличие аллергии."
                    case .spanish: "Indicaste que tienes alergias."
                    case .korean: "알레르기가 있다고 표시했습니다."
                    case .german: "Du hast eine Allergie angegeben."
                    }
                case .reducedMobility:
                    switch l {
                    case .english: "You’ve noted limited mobility."
                    case .chinese: "你提到行动不便。"
                    case .french: "Vous avez signalé une mobilité réduite."
                    case .japanese: "移動に配慮が必要と記載しています。"
                    case .russian: "Вы отметили ограниченную мобильность."
                    case .spanish: "Indicaste movilidad reducida."
                    case .korean: "거동이 불편하다고 표시했습니다."
                    case .german: "Du hast eingeschränkte Mobilität angegeben."
                    }
                case .withChildren:
                    switch l {
                    case .english: "You’re travelling with children."
                    case .chinese: "你会带孩子一起旅行。"
                    case .french: "Vous voyagez avec des enfants."
                    case .japanese: "子どもと一緒に旅行します。"
                    case .russian: "Вы путешествуете с детьми."
                    case .spanish: "Viajas con niños."
                    case .korean: "아이와 함께 여행합니다."
                    case .german: "Du reist mit Kindern."
                    }
                case .withSeniors:
                    switch l {
                    case .english: "You’re travelling with older people."
                    case .chinese: "你会和长辈一起旅行。"
                    case .french: "Vous voyagez avec des seniors."
                    case .japanese: "高齢の方と一緒に旅行します。"
                    case .russian: "Вы путешествуете с пожилыми людьми."
                    case .spanish: "Viajas con personas mayores."
                    case .korean: "어르신과 함께 여행합니다."
                    case .german: "Du reist mit Senioren."
                    }
                case .other, nil: nil
                }
            }
            let separator = switch l {
            case .chinese, .japanese: ""
            case .english, .french, .russian, .spanish, .korean, .german: " "
            }
            if !needs.isEmpty { result.append(needs.joined(separator: separator)) }
            if let other = nonBlank(profile.needsOther) {
                let line = switch l {
                case .english: "You noted “\(other)”"
                case .chinese: "你还写道「\(other)」"
                case .french: "Vous avez noté « \(other) »"
                case .japanese: "「\(other)」とも記載しています"
                case .russian: "Вы добавили: «\(other)»"
                case .spanish: "También anotaste “\(other)”"
                case .korean: "“\(other)”(이)라고도 적었습니다"
                case .german: "Du hast notiert: „\(other)“"
                }
                result.append(line)
            }
            let help = profile.helpWith.compactMap { LioMeProfileCodes.helpWith($0, l) }
            if !help.isEmpty {
                let list = joined(help, l)
                let line = switch l {
                case .english: "You’d like my help with \(list)."
                case .chinese: "你希望我在\(list)方面帮忙。"
                case .french: "Vous souhaitez mon aide pour \(list)."
                case .japanese: "\(list)でのサポートを希望しています。"
                case .russian: "Вы хотели бы получать помощь в вопросах: \(list)."
                case .spanish: "Quieres que te ayude con \(list)."
                case .korean: "\(list)에 대해 도움을 원합니다."
                case .german: "Du wünschst dir meine Hilfe bei \(list)."
                }
                result.append(line)
            }
        }
        for memory in memories where memory.personalLongTerm && !memory.deactivated {
            let line = switch l {
            case .english: "You said “\(memory.text)”"
            case .chinese: "你说过「\(memory.text)」"
            case .french: "Vous avez dit « \(memory.text) »"
            case .japanese: "「\(memory.text)」と伝えました"
            case .russian: "Вы сказали: «\(memory.text)»"
            case .spanish: "Dijiste “\(memory.text)”"
            case .korean: "“\(memory.text)”(이)라고 말했습니다"
            case .german: "Du hast gesagt: „\(memory.text)“"
            }
            result.append(line)
        }
        return result
    }

    private static func nameAndAgeSentence(name: String, age: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Your name is \(name), and you’re about \(age)."
        case .chinese: "你叫\(name)，今年大约 \(age) 岁。"
        case .french: "Vous vous appelez \(name) et vous avez environ \(age) ans."
        case .japanese: "お名前は\(name)さんで、年齢はおよそ\(age)歳です。"
        case .russian:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Вас зовут {name}, вам примерно {count} год.",
                    few: "Вас зовут {name}, вам примерно {count} года.",
                    many: "Вас зовут {name}, вам примерно {count} лет.",
                    other: "Вас зовут {name}, вам примерно {count} лет."
                ).resolve(count: age, for: .russian),
                arguments: ["name": name, "count": String(age)]
            )
        case .spanish: "Te llamas \(name) y tienes unos \(age) años."
        case .korean: "이름은 \(name)님이며, 나이는 약 \(age)세입니다."
        case .german: "Du heißt \(name) und bist ungefähr \(age) Jahre alt."
        }
    }

    private static func ageSentence(age: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "You’re about \(age)."
        case .chinese: "你今年大约 \(age) 岁。"
        case .french: "Vous avez environ \(age) ans."
        case .japanese: "年齢はおよそ\(age)歳です。"
        case .russian:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Вам примерно {count} год.",
                    few: "Вам примерно {count} года.",
                    many: "Вам примерно {count} лет.",
                    other: "Вам примерно {count} лет."
                ).resolve(count: age, for: .russian),
                arguments: ["count": String(age)]
            )
        case .spanish: "Tienes unos \(age) años."
        case .korean: "나이는 약 \(age)세입니다."
        case .german: "Du bist ungefähr \(age) Jahre alt."
        }
    }

    private static func approximateAge(_ value: String, now: Date) -> Int? {
        guard let birth = birthComponents(value), birth.year >= 1900 else { return nil }
        // ME-PROFILE.1 measures completed years in UTC, after the birth month.
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        let years = calendar.component(.year, from: now) - birth.year
        let age = years - (calendar.component(.month, from: now) <= birth.month ? 1 : 0)
        return age >= 0 ? age : nil
    }

    /// Three to six sentences from fixed templates, in the order of the groups below them. Deactivated memories are
    /// left out: Lio is not using them. With nothing known it is a single line that says so.
    static func narrative(profile: LioMeProfile?, memories: [LioUnderstandingMemoryItem],
                          language l: LioLanguage) -> [String] {
        var sentences: [String] = []
        if let profile {
            if let name = nonBlank(profile.preferredName) {
                let line = switch l {
                case .english: "You asked to be called \(name)."
                case .chinese: "你填的称呼是 \(name)。"
                case .french: "Vous avez choisi le nom \(name)."
                case .japanese: "呼び名は \(name) と登録されています。"
                case .russian: "Вы указали имя \(name)."
                case .spanish: "Elegiste que te llamemos \(name)."
                case .korean: "호칭을 \(name)(으)로 설정했습니다."
                case .german: "Du möchtest \(name) genannt werden."
                }
                sentences.append(line)
            }
            if let month = profile.birthYearMonth.flatMap({ birthText($0, l) }) {
                let line = switch l {
                case .english: "You were born in \(month)."
                case .chinese: "你出生于 \(month)。"
                case .french: "Vous êtes né(e) en \(month)."
                case .japanese: "\(month)生まれです。"
                case .russian: "Дата рождения: \(month)."
                case .spanish: "Naciste en \(month)."
                case .korean: "\(month) 출생입니다."
                case .german: "Du bist im \(month) geboren."
                }
                sentences.append(line)
            }
            let help = profile.helpWith.compactMap { LioMeProfileCodes.helpWith($0, l) }
            if !help.isEmpty {
                let list = joined(help, l)
                let line = switch l {
                case .english: "You most often need help with \(list)."
                case .chinese: "你最常需要的帮助：\(list)。"
                case .french: "Vous demandez le plus souvent de l’aide pour \(list)."
                case .japanese: "よく手伝ってほしいこと：\(list)。"
                case .russian: "Чаще всего вам нужна помощь: \(list)."
                case .spanish: "Sueles necesitar ayuda con \(list)."
                case .korean: "가장 자주 도움이 필요한 항목: \(list)."
                case .german: "Am häufigsten wünschst du dir Hilfe bei \(list)."
                }
                sentences.append(line)
            }
            var wishes = profile.needs.compactMap { LioMeProfileCodes.need($0, l) }
            if let other = nonBlank(profile.needsOther) { wishes.append(other) }
            if !wishes.isEmpty {
                let list = joined(wishes, l)
                let line = switch l {
                case .english: "Noted in your profile: \(list)."
                case .chinese: "你的资料里记着：\(list)。"
                case .french: "Indiqué dans votre profil : \(list)."
                case .japanese: "プロフィールに記載：\(list)。"
                case .russian: "Указано в профиле: \(list)."
                case .spanish: "Anotado en tu perfil: \(list)."
                case .korean: "프로필에 기록된 내용: \(list)."
                case .german: "In deinem Profil hinterlegt: \(list)."
                }
                sentences.append(line)
            }
        }
        let used = memories.filter { !$0.deactivated }
        var categories: [String] = []
        for item in used where !categories.contains(item.category) { categories.append(item.category) }
        guard !(sentences.isEmpty && used.isEmpty) else {
            let empty = switch l {
            case .english: "Lio doesn’t know anything about you yet. Tell Lio what you like when you chat."
            case .chinese: "Lio 还不了解你。聊天时告诉 Lio 你喜欢什么。"
            case .french: "Lio ne vous connaît pas encore. Dites-lui ce que vous aimez dans le chat."
            case .japanese: "Lio はまだあなたのことを知りません。チャットで好みを伝えてみてください。"
            case .russian: "Lio пока ничего о вас не знает. Расскажите в чате, что вам нравится."
            case .spanish: "Lio aún no te conoce. Cuéntale lo que te gusta en el chat."
            case .korean: "Lio가 아직 회원님을 잘 몰라요. 채팅에서 취향을 알려 주세요."
            case .german: "Lio weiß noch nichts über dich. Erzähl Lio im Chat, was dir gefällt."
            }
            return [empty]
        }
        if !used.isEmpty {
            sentences.append(rememberedCountSentence(used.count, l))
        }
        let closing = switch l {
        case .english: "You can change or delete any of it below."
        case .chinese: "下面每一条你都可以修改或删除。"
        case .french: "Vous pouvez modifier ou supprimer chaque élément ci-dessous."
        case .japanese: "下の各項目はいつでも変更・削除できます。"
        case .russian: "Любую запись ниже можно изменить или удалить."
        case .spanish: "Puedes cambiar o eliminar cualquiera de estos datos abajo."
        case .korean: "아래 항목은 언제든지 수정하거나 삭제할 수 있습니다."
        case .german: "Du kannst jeden Eintrag unten ändern oder löschen."
        }
        for category in categories where sentences.count < 5 {
            guard let first = used.first(where: { $0.category == category }) else { continue }
            let text = trimmedSentence(first.text)
            let line = switch l {
            case .english: "\(category): “\(text)”."
            case .chinese: "\(category)：「\(text)」。"
            case .french: "\(category) : « \(text) »."
            case .japanese: "\(category)：「\(text)」。"
            case .russian: "\(category): «\(text)»."
            case .spanish: "\(category): “\(text)”."
            case .korean: "\(category): “\(text)”."
            case .german: "\(category): „\(text)“."
            }
            sentences.append(line)
        }
        if sentences.count < 2 {
            // Lio reads saved memories and not the profile, so only memories may be said to shape its suggestions.
            let usesMemories = switch l {
            case .english: "Lio uses this to make its suggestions fit you."
            case .chinese: "Lio 会据此让建议更适合你。"
            case .french: "Lio s’appuie dessus pour adapter ses suggestions."
            case .japanese: "Lio はこれをもとに提案を合わせます。"
            case .russian: "Lio использует это, чтобы подбирать подходящие советы."
            case .spanish: "Lio usa esto para adaptar sus sugerencias a ti."
            case .korean: "Lio가 이를 바탕으로 더 맞는 제안을 드립니다."
            case .german: "Lio nutzt das, um Empfehlungen besser an dich anzupassen."
            }
            sentences.append(used.isEmpty ? notUsedInAnswers(l) : usesMemories)
        }
        sentences.append(closing)
        return Array(sentences.prefix(6))
    }

    private static func rememberedCountSentence(_ count: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english:
            count == 1
                ? "You’ve asked Lio to remember one thing."
                : "You’ve asked Lio to remember \(count) things."
        case .chinese:
            "你让 Lio 记住了 \(count) 件事。"
        case .french:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Vous avez demandé à Lio de retenir {count} élément.",
                    other: "Vous avez demandé à Lio de retenir {count} éléments."
                ).resolve(count: count, for: .french),
                arguments: ["count": String(count)]
            )
        case .japanese:
            "Lio に \(count) 件のことを覚えておくよう頼みました。"
        case .russian:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Вы попросили Lio запомнить {count} факт.",
                    few: "Вы попросили Lio запомнить {count} факта.",
                    many: "Вы попросили Lio запомнить {count} фактов.",
                    other: "Вы попросили Lio запомнить {count} фактов."
                ).resolve(count: count, for: .russian),
                arguments: ["count": String(count)]
            )
        case .spanish:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Le pediste a Lio que recuerde {count} cosa.",
                    other: "Le pediste a Lio que recuerde {count} cosas."
                ).resolve(count: count, for: .spanish),
                arguments: ["count": String(count)]
            )
        case .korean:
            "Lio에게 \(count)가지를 기억해 달라고 했어요."
        case .german:
            count == 1
                ? "Du hast Lio gebeten, sich 1 Sache zu merken."
                : "Du hast Lio gebeten, sich \(count) Sachen zu merken."
        }
    }

    /// The sentences under "What Lio knows about you": saved memories only.
    static func memoryNarrative(_ memories: [LioUnderstandingMemoryItem], language l: LioLanguage) -> [String] {
        narrative(profile: nil, memories: memories, language: l)
    }

    /// The sentences under "Your profile", without the line about Lio, which that card always shows. Empty when no
    /// stored field has a sentence.
    static func profileNarrative(_ profile: LioMeProfile, language l: LioLanguage) -> [String] {
        let sentences = narrative(profile: profile, memories: [], language: l)
        guard sentences != narrative(profile: nil, memories: [], language: l) else { return [] }
        return sentences.filter { $0 != notUsedInAnswers(l) }
    }

    static func notUsedInAnswers(_ l: LioLanguage) -> String {
        switch l {
        case .english: "These are only saved in your account. Lio doesn’t use them when answering."
        case .chinese: "这些只保存在你的账号里，Lio 回答时不会用到。"
        case .french: "Ces informations sont enregistrées uniquement dans votre compte. Lio ne les utilise pas pour répondre."
        case .japanese: "これらはアカウントに保存されるだけで、Lio の回答には使われません。"
        case .russian: "Эти данные хранятся только в вашем аккаунте. Lio не использует их в ответах."
        case .spanish: "Estos datos solo se guardan en tu cuenta. Lio no los usa al responder."
        case .korean: "이 정보는 계정에만 저장되며 Lio가 답변할 때 사용하지 않습니다."
        case .german: "Diese Angaben bleiben nur in deinem Konto gespeichert. Lio nutzt sie nicht für Antworten."
        }
    }

    /// Latest visible record date only. It cannot represent edits, withdrawal or deletion.
    static func updatedAt(profile: LioMeProfile?, memories: [LioUnderstandingMemoryItem]) -> Date? {
        (memories.map(\.recordedAt) + [profile?.updatedAt].compactMap { $0 }).max()
    }

    /// `2026-12-15 14:32`, in the device's time zone.
    static func timestamp(_ date: Date, timeZone: TimeZone = .current) -> String {
        LioCachedFormatters.formatTimestamp(date, timeZone: timeZone)
    }

    static func birthComponents(_ value: String) -> (year: Int, month: Int)? {
        let parts = value.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0].count == 4, parts[1].count == 2,
              let year = Int(parts[0]), let month = Int(parts[1]), (1...12).contains(month) else { return nil }
        return (year, month)
    }

    static func birthText(_ value: String, _ l: LioLanguage) -> String? {
        guard let (year, month) = birthComponents(value) else { return nil }
        switch l {
        case .chinese:
            return "\(year) 年 \(month) 月"
        case .english:
            let names = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                         "October", "November", "December"]
            return "\(names[month - 1]) \(year)"
        case .french:
            let names = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                         "octobre", "novembre", "décembre"]
            return "\(names[month - 1]) \(year)"
        case .japanese:
            return "\(year)年\(month)月"
        case .russian:
            let names = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь",
                         "октябрь", "ноябрь", "декабрь"]
            return "\(names[month - 1]) \(year)"
        case .spanish:
            let names = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
                         "octubre", "noviembre", "diciembre"]
            return "\(names[month - 1]) de \(year)"
        case .korean:
            return "\(year)년 \(month)월"
        case .german:
            let names = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
                         "Oktober", "November", "Dezember"]
            return "\(names[month - 1]) \(year)"
        }
    }

    static let nameLimit = 30

    /// A name the profile accepts: 1–30 characters after trimming, on one line.
    static func validName(_ text: String) -> String? {
        let name = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard (1...nameLimit).contains(name.unicodeScalars.count),
              name.rangeOfCharacter(from: .newlines) == nil else { return nil }
        return name
    }

    private static func nonBlank(_ text: String?) -> String? {
        guard let value = text?.trimmingCharacters(in: .whitespacesAndNewlines), !value.isEmpty else { return nil }
        return value
    }

    private static func capitalizedFirst(_ text: String) -> String {
        text.prefix(1).uppercased() + text.dropFirst()
    }

    private static func trimmedSentence(_ text: String) -> String {
        var value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        while let last = value.last, ".。!！".contains(last) { value.removeLast() }
        return value.replacingOccurrences(of: "\n", with: " ")
    }

    private static func joined(_ words: [String], _ l: LioLanguage) -> String {
        switch l {
        case .english:
            guard words.count > 1, let last = words.last else { return words.first ?? "" }
            return words.dropLast().joined(separator: ", ") + " and " + last
        case .chinese:
            return words.joined(separator: "、")
        case .french, .japanese, .russian, .spanish, .korean, .german:
            return LioLocalizedFormat.list(words, kind: .and, language: l)
        }
    }
}

/// Rebind the transport on warm restoration, without replacing the account's draft.
struct LioMeReadKey: Equatable {
    let owner: LioProfileSetupClient.Owner?
    let session: LioSessionAvailability?
    let active: Bool
}

/// What the profile rows show and change. Reads once per appearance; a failed read leaves what was last shown.
@MainActor @Observable final class LioMeProfileModel {
    private(set) var profile: LioMeProfile?
    private(set) var readFailed = false
    private(set) var saving = false
    private(set) var failed = false
    private(set) var conflicted = false
    private var editingSession: UUID?
    /// Set when the service refused the last change because of the birth month.
    private(set) var refusedUnderAge: Int?
    @ObservationIgnored private var source: LioMeProfileSource?
    @ObservationIgnored private var revision = 0

    private var transportRevision: UUID?
    private var ready = true
    // The source is observation-ignored. Read the observed profile even before the first load.
    var editable: Bool { ready && profile != nil && source != nil }

    func visibleProfile(for owner: LioProfileSetupClient.Owner?) -> LioMeProfile? {
        // Observe the first publication even while the unobserved source is still unbound.
        guard ready, let profile, source?.owner == owner else { return nil }
        return profile
    }

    func load(_ source: LioMeProfileSource?, session: LioSessionAvailability? = nil) async {
        guard !Task.isCancelled else { return }
        transportRevision = session?.revision
        readFailed = false
        ready = session?.available != false
        revision += 1
        guard ready else { return }
        if source?.owner != self.source?.owner || source == nil {
            editingSession = UUID()
            profile = nil
            saving = false
            failed = false
            conflicted = false
            refusedUnderAge = nil
        }
        self.source = source
        guard let source else { return }
        let started = revision
        do {
            let value = try await source.load()
            guard started == revision, !Task.isCancelled else { return }
            publish(value)
        } catch LioProfileFailure.off {
            // The service has the profile switched off: nothing to show or edit.
            if started == revision, !Task.isCancelled { profile = nil }
        } catch {
            if started == revision, !Task.isCancelled { readFailed = true }
        }
    }

    private func publish(_ value: LioMeProfile) {
        readFailed = false
        var current = value
        current.editingSession = editingSession
        profile = current
    }

    /// A change of owner invalidates the snapshot even when the first account signs back in.
    func isCurrent(_ shown: LioMeProfile) -> Bool { shown.editingSession == editingSession }

    /// A retired transport may leave the draft current, but only a current write can set failed.
    func shouldReportFailure(for shown: LioMeProfile) -> Bool { failed && isCurrent(shown) }

    /// A confirmation uses the row as it was shown, even if a later refresh finished in the meantime.
    @discardableResult func change(from shown: LioMeProfile? = nil, _ edit: (LioMeProfile) -> LioMeProfile) async -> Bool {
        guard let source, let original = shown ?? profile else { return false }
        return await save(from: original, to: edit(original), using: source.save)
    }

    @discardableResult func saveEdits(from shown: LioMeProfile, to wanted: LioMeProfile) async -> Bool {
        guard let source else { return false }
        return await save(from: shown, to: wanted, using: source.edit ?? source.save)
    }

    private func save(from shown: LioMeProfile, to wanted: LioMeProfile,
                      using write: @MainActor (LioMeProfile, LioMeProfile) async throws -> LioMeProfile) async -> Bool {
        guard isCurrent(shown), editable, !saving else { return false }
        let transport = transportRevision
        saving = true
        failed = false
        conflicted = false
        refusedUnderAge = nil
        revision += 1
        defer { if isCurrent(shown) { saving = false } }
        do {
            let kept = try await write(shown, wanted)
            guard isCurrent(shown), ready, transport == transportRevision else { return false }
            revision += 1
            publish(kept)
            return true
        } catch {
            guard isCurrent(shown), ready, transport == transportRevision else { return false }
            if let conflict = error as? LioMeProfileConflict {
                revision += 1
                publish(conflict.current)
                conflicted = true
            }
            if case LioProfileFailure.underMinAge(let age) = error { refusedUnderAge = age }
            if case LioProfileFailure.off = error { profile = nil }
            failed = true
            return false
        }
    }

    func clearFailure() { failed = false }
}
