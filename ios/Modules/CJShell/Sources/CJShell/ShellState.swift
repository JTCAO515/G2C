import CJLioUser
import Foundation
import Observation

public enum ShellLanguage: String, CaseIterable, Codable, Hashable, Sendable {
    case english = "en"
    case chinese = "zh-Hans"
    case french = "fr-FR"
    case japanese = "ja-JP"
    case russian = "ru-RU"
    case spanish = "es"
    case korean = "ko-KR"
    case german = "de-DE"

    public var bcp47: String { lioLanguage.bcp47 }
    public var wireCode: String { lioLanguage.wireCode }
    public var nativeDisplayName: String { lioLanguage.nativeDisplayName }
    public var isHanScript: Bool { lioLanguage.isHanScript }
    public var locale: Locale { lioLanguage.locale }

    public var lioLanguage: LioLanguage {
        switch self {
        case .english: .english
        case .chinese: .chinese
        case .french: .french
        case .japanese: .japanese
        case .russian: .russian
        case .spanish: .spanish
        case .korean: .korean
        case .german: .german
        }
    }

    public init(_ language: LioLanguage) {
        switch language {
        case .english: self = .english
        case .chinese: self = .chinese
        case .french: self = .french
        case .japanese: self = .japanese
        case .russian: self = .russian
        case .spanish: self = .spanish
        case .korean: self = .korean
        case .german: self = .german
        }
    }

    public init(normalizing raw: String) {
        self.init(LioLanguage(normalizing: raw))
    }

    public func pick(
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) -> String {
        lioLanguage.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }

    /// Legacy binary helper kept for compatibility; non-Chinese languages always fall back to `english`.
    public func text(_ english: String, _ chinese: String) -> String {
        self == .chinese ? chinese : english
    }
}

public extension LioLanguage {
    init(_ language: ShellLanguage) {
        self = language.lioLanguage
    }

    var shellLanguage: ShellLanguage {
        ShellLanguage(self)
    }
}

public enum ShellTab: String, CaseIterable, Codable, Sendable {
    case assistant, trips, plugins, memory

    public func title(_ language: ShellLanguage) -> String {
        switch self {
        case .assistant:
            language.pick(en: "Assistant", zh: "助手", fr: "Assistant", ja: "アシスタント", ru: "Помощник", es: "Asistente", ko: "어시스턴트", de: "Assistent")
        case .trips:
            language.pick(en: "Trips", zh: "行程", fr: "Voyages", ja: "旅程", ru: "Поездки", es: "Viajes", ko: "여행", de: "Reisen")
        case .plugins:
            language.pick(en: "Plugins", zh: "插件", fr: "Modules", ja: "プラグイン", ru: "Модули", es: "Complementos", ko: "플러그인", de: "Module")
        case .memory:
            language.pick(en: "Memory", zh: "记忆", fr: "Mémoire", ja: "メモリ", ru: "Память", es: "Memoria", ko: "메모리", de: "Speicher")
        }
    }
}

/// Presentation only. These are not API outcomes, auth states or save receipts.
public enum ShellPageState: String, CaseIterable, Codable, Sendable {
    case notConnected, empty, loading, failed, offline, unknown
}

public enum MemoryGroup: String, CaseIterable, Codable, Sendable {
    case facts, experiences, preferences

    public func title(_ language: ShellLanguage) -> String {
        switch self {
        case .facts:
            language.pick(en: "Facts", zh: "事实", fr: "Faits", ja: "基本情報", ru: "Факты", es: "Datos", ko: "기본 정보", de: "Fakten")
        case .experiences:
            language.pick(en: "Experiences", zh: "经历", fr: "Expériences", ja: "体験", ru: "Опыт", es: "Experiencias", ko: "경험", de: "Erlebnisse")
        case .preferences:
            language.pick(en: "Preferences", zh: "偏好", fr: "Préférences", ja: "好み", ru: "Предпочтения", es: "Preferencias", ko: "선호", de: "Vorlieben")
        }
    }
}

public enum TripRoute: Hashable, Sendable { case detail, proposal, originalAction }

public enum MemoryRoute: Hashable, Sendable {
    case group(MemoryGroup)
    case account, accountDeletion, language, help, privacy, support
    case memoryItems, memoryDetail, manualMemory, memoryActions
    case typedMemoryDetail(owner: UUID,itemID: Data)
    case feedback(FeedbackContainerEntry?)
    case memoryHistory, memoryCandidates, memoryErasure
}

/// Retained opaquely during UI navigation; never an authority or an ID generator.
/// The domain owner supplies and clears references when identity changes.
public struct ShellContext: Equatable, Sendable {
    public var conversationReference: String?
    public var tripReference: String?
    public init(conversationReference: String? = nil, tripReference: String? = nil) {
        self.conversationReference = conversationReference
        self.tripReference = tripReference
    }
}

/// UI-local opaque generation, not a principal, session ID or authentication proof.
public struct ShellGeneration: Equatable, Sendable {
    fileprivate let value = UUID()
    fileprivate init() {}
}

public struct ShellPresentation: Equatable, Sendable {
    public var context: ShellContext
    public var assistantBody: String?
    public var assistant: ShellPageState
    public var trips: ShellPageState
    public var memory: ShellPageState
    public init(context: ShellContext = ShellContext(), assistantBody: String? = nil,
                assistant: ShellPageState = .notConnected, trips: ShellPageState = .notConnected,
                memory: ShellPageState = .notConnected) {
        self.context = context
        self.assistantBody = assistantBody
        self.assistant = assistant
        self.trips = trips
        self.memory = memory
    }
}

@MainActor @Observable
public final class ShellState {
    public static let contractVersion = "UI@1.1"
    public static let languageKey = "cj.ui.language.v1"
    public var selectedTab: ShellTab = .assistant
    public var tripPath: [TripRoute] = []
    public var memoryPath: [MemoryRoute] = []
    public private(set) var draftRevision = UUID()
    public var draft = "" { didSet { draftRevision = UUID() } }
    public internal(set) var messageBindingBlocked = false
    @ObservationIgnored weak var originalUsageContainerHost: OriginalUsageContainerHost?
    @ObservationIgnored weak var usageContainerHost: UsageContainerHost?
    @ObservationIgnored weak var runContainerHost: RunContainerHost?
    @ObservationIgnored weak var answerFeedbackHost: FeedbackContainerHost?
    @ObservationIgnored weak var generalFeedbackHost: FeedbackContainerHost?
    @ObservationIgnored weak var needsContainerHost: NeedsContainerHost?
    @ObservationIgnored weak var tripContainerHost: TripContainerHost?
    @ObservationIgnored weak var memoryContainerHost: MemoryContainerHost?
    @ObservationIgnored weak var memoryHistoryContainerHost: MemoryHistoryContainerHost?
    @ObservationIgnored weak var memoryCandidateContainerHost: MemoryCandidateContainerHost?
    @ObservationIgnored weak var typedMemoryContainerHost: TypedMemoryContainerHost?
    @ObservationIgnored weak var serverHistoryHost: ServerHistoryHost?
    @ObservationIgnored weak var messageHost: AssistantMessageHost?
    public private(set) var generation = ShellGeneration()
    /// Local displayed-answer revision only; the trusted root supplies actual message/run references.
    public private(set) var assistantContentRevision = UUID()
    public private(set) var presentation = ShellPresentation()
    public var context: ShellContext { presentation.context }
    public var assistantBody: String? { presentation.assistantBody }
    public var assistantState: ShellPageState { presentation.assistant }
    public var tripsState: ShellPageState { presentation.trips }
    public var memoryState: ShellPageState { presentation.memory }
    public private(set) var language: ShellLanguage
    public private(set) var invalidStoredLanguage = false
    @ObservationIgnored private let preferences: UserDefaults

    public init(preferences: UserDefaults = .standard) {
        self.preferences = preferences
        let stored = preferences.string(forKey: Self.languageKey)
        language = stored.flatMap(ShellLanguage.init(rawValue:)) ?? .english
        invalidStoredLanguage = stored != nil && ShellLanguage(rawValue: stored ?? "") == nil
    }

    public func selectLanguage(_ value: ShellLanguage) {
        preferences.set(value.rawValue, forKey: Self.languageKey)
        language = value
        invalidStoredLanguage = false
    }

    /// Host calls synchronously before changing identity or accepting new account work.
    /// This only clears local UI; it does not revoke credentials or cancel remote work.
    @discardableResult public func invalidateIdentity() -> ShellGeneration {
        invalidateIdentity(preservingCleanupNavigation: false)
    }
    /// A trusted cleanup root retains only the non-business cleanup destination.
    /// Account switch/logout still use invalidateIdentity and clear every route.
    @discardableResult public func retireBusinessForCleanup() -> ShellGeneration {
        invalidateIdentity(preservingCleanupNavigation: true)
    }
    private func invalidateIdentity(preservingCleanupNavigation: Bool) -> ShellGeneration {
        let invalidatedGeneration = ShellGeneration()
        messageBindingBlocked = true
        generation = invalidatedGeneration
        draft = ""
        contextReset(preservingCleanupNavigation: preservingCleanupNavigation)
        // Publish the fence and clear private UI before a resource callback can reenter.
        // No outer-lifetime mutation is allowed after this callback.
        originalUsageContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        usageContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        runContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        answerFeedbackHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        generalFeedbackHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        needsContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        tripContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        memoryContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        memoryHistoryContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        memoryCandidateContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        typedMemoryContainerHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        serverHistoryHost?.invalidate()
        guard generation == invalidatedGeneration else { return invalidatedGeneration }
        messageHost?.invalidate()
        return invalidatedGeneration
    }

    private func contextReset(preservingCleanupNavigation: Bool = false) {
        if preservingCleanupNavigation {
            if memoryPath != [.accountDeletion] && memoryPath != [.account, .accountDeletion] {
                memoryPath = [.accountDeletion]
            }
        } else { memoryPath = [] }
        tripPath = []
        assistantContentRevision = UUID()
        presentation = ShellPresentation()
    }

    /// Capture generation before work, retain it across awaits, and apply only here.
    /// An old instance's generation is also rejected. Caller remains responsible for auth.
    @discardableResult
    public func apply(_ value: ShellPresentation, for capturedGeneration: ShellGeneration) -> Bool {
        guard generation == capturedGeneration else { return false }
        // Every new displayed presentation retires the old answer-feedback association.
        // General feedback remains independent. The root may bind the new actual references afterward.
        answerFeedbackHost?.invalidate()
        guard generation == capturedGeneration else { return false }
        assistantContentRevision = UUID()
        presentation = value
        return true
    }

    public var hasDraft: Bool { !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    // MESSAGE/RUN are not consumed. No method clears a draft or pretends to send.
    public var canSend: Bool { false }
}
