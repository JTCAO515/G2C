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

/// The words for the fixed profile codes. A code this build does not know is not shown.
enum LioMeProfileCodes {
    static func helpWith(_ code: String, _ l: LioLanguage) -> String? {
        switch code {
        case "plan_trip": l.text("planning trips", "规划行程")
        case "translate": l.text("translation", "翻译沟通")
        case "pay_transport": l.text("payments and transport", "支付与交通")
        case "food": l.text("food recommendations", "吃喝推荐")
        case "emergency": l.text("emergency help", "应急求助")
        default: nil
        }
    }

    static func need(_ code: String, _ l: LioLanguage) -> String? {
        switch code {
        case "vegetarian": l.text("Vegetarian", "素食")
        case "halal": l.text("Halal", "清真")
        case "allergy": l.text("Allergies", "过敏")
        case "reduced_mobility": l.text("Limited mobility", "行动不便")
        case "with_children": l.text("Travelling with children", "带小孩")
        case "with_seniors": l.text("Travelling with older people", "带老人")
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
            switch self {
            case .basics: ("Basics", "基本信息")
            case .help: ("What you most often need help with", "你最常需要的帮助")
            case .health: ("Food and health", "饮食与健康需求")
            case .travel: ("Travel and companions", "出行与同行人")
            case .preferences: ("Preferences and habits", "偏好与习惯")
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
            l.text("What you filled in above is only saved in your account. Lio doesn’t use it when answering.",
                   "上面「你填的」这些只保存在你的账号里，Lio 回答时不会用到。")
        }
    }
}

/// One line of the card (#3375), top to bottom.
enum LioMeCardItem: Identifiable, Equatable {
    enum Part: String {
        case filledIn, remembers

        func titles() -> (en: String, zh: String) {
            switch self {
            case .filledIn: ("What you filled in", "你填的")
            case .remembers: ("What Lio remembers", "Lio 记住的")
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
                basics.append(.init(id: "profile.name", text: l.text("Name: \(name)", "称呼：\(name)"), field: .name))
            }
            if let month = profile.birthYearMonth.flatMap({ birthText($0, l) }) {
                basics.append(.init(id: "profile.birth", text: l.text("Born: \(month)", "出生年月：\(month)"), field: .birth))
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
                health.append(.init(id: "profile.need.other", text: l.text("Something else", "其他"), field: .needsOther))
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
                result.append(l.text("Your name is \(name), and you’re about \(age).", "你叫\(name)，今年大约 \(age) 岁。"))
            case let (name?, nil): result.append(l.text("Your name is \(name).", "你叫\(name)。"))
            case let (nil, age?): result.append(l.text("You’re about \(age).", "你今年大约 \(age) 岁。"))
            case (nil, nil): break
            }
            let needs = profile.needs.compactMap { code -> String? in
                switch LioProfileNeed(rawValue: code) {
                case .vegetarian: l.text("You prefer vegetarian meals.", "你吃素。")
                case .halal: l.text("You prefer halal meals.", "你需要清真餐食。")
                case .allergy: l.text("You’ve noted an allergy.", "你提到有过敏情况。")
                case .reducedMobility: l.text("You’ve noted limited mobility.", "你提到行动不便。")
                case .withChildren: l.text("You’re travelling with children.", "你会带孩子一起旅行。")
                case .withSeniors: l.text("You’re travelling with older people.", "你会和长辈一起旅行。")
                case .other, nil: nil
                }
            }
            if !needs.isEmpty { result.append(needs.joined(separator: l.text(" ", ""))) }
            if let other = nonBlank(profile.needsOther) {
                result.append(l.text("You noted “\(other)”", "你还写道「\(other)」"))
            }
            let help = profile.helpWith.compactMap { LioMeProfileCodes.helpWith($0, l) }
            if !help.isEmpty {
                result.append(l.text("You’d like my help with \(joined(help, l)).", "你希望我在\(joined(help, l))方面帮忙。"))
            }
        }
        for memory in memories where memory.personalLongTerm && !memory.deactivated {
            result.append(l.text("You said “\(memory.text)”", "你说过「\(memory.text)」"))
        }
        return result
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
                sentences.append(l.text("You asked to be called \(name).", "你填的称呼是 \(name)。"))
            }
            if let month = profile.birthYearMonth.flatMap({ birthText($0, l) }) {
                sentences.append(l.text("You were born in \(month).", "你出生于 \(month)。"))
            }
            let help = profile.helpWith.compactMap { LioMeProfileCodes.helpWith($0, l) }
            if !help.isEmpty {
                sentences.append(l.text("You most often need help with \(joined(help, l)).", "你最常需要的帮助：\(joined(help, l))。"))
            }
            var wishes = profile.needs.compactMap { LioMeProfileCodes.need($0, l) }
            if let other = nonBlank(profile.needsOther) { wishes.append(other) }
            if !wishes.isEmpty {
                sentences.append(l.text("Noted in your profile: \(joined(wishes, l)).", "你的资料里记着：\(joined(wishes, l))。"))
            }
        }
        let used = memories.filter { !$0.deactivated }
        var categories: [String] = []
        for item in used where !categories.contains(item.category) { categories.append(item.category) }
        guard !(sentences.isEmpty && used.isEmpty) else {
            return [l.text("Lio doesn’t know anything about you yet. Tell Lio what you like when you chat.",
                           "Lio 还不了解你。聊天时告诉 Lio 你喜欢什么。")]
        }
        if !used.isEmpty {
            sentences.append(used.count == 1
                ? l.text("You’ve asked Lio to remember one thing.", "你让 Lio 记住了 1 件事。")
                : l.text("You’ve asked Lio to remember \(used.count) things.", "你让 Lio 记住了 \(used.count) 件事。"))
        }
        let closing = l.text("You can change or delete any of it below.", "下面每一条你都可以修改或删除。")
        for category in categories where sentences.count < 5 {
            guard let first = used.first(where: { $0.category == category }) else { continue }
            let text = trimmedSentence(first.text)
            sentences.append(l.text("\(category): “\(text)”.", "\(category)：「\(text)」。"))
        }
        if sentences.count < 2 {
            // Lio reads saved memories and not the profile, so only memories may be said to shape its suggestions.
            sentences.append(used.isEmpty ? notUsedInAnswers(l)
                : l.text("Lio uses this to make its suggestions fit you.", "Lio 会据此让建议更适合你。"))
        }
        sentences.append(closing)
        return Array(sentences.prefix(6))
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
        l.text("These are only saved in your account. Lio doesn’t use them when answering.", "这些只保存在你的账号里，Lio 回答时不会用到。")
    }

    /// Latest visible record date only. It cannot represent edits, withdrawal or deletion.
    static func updatedAt(profile: LioMeProfile?, memories: [LioUnderstandingMemoryItem]) -> Date? {
        (memories.map(\.recordedAt) + [profile?.updatedAt].compactMap { $0 }).max()
    }

    /// `2026-12-15 14:32`, in the device's time zone.
    static func timestamp(_ date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = timeZone
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        return formatter.string(from: date)
    }

    static func birthComponents(_ value: String) -> (year: Int, month: Int)? {
        let parts = value.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0].count == 4, parts[1].count == 2,
              let year = Int(parts[0]), let month = Int(parts[1]), (1...12).contains(month) else { return nil }
        return (year, month)
    }

    static func birthText(_ value: String, _ l: LioLanguage) -> String? {
        guard let (year, month) = birthComponents(value) else { return nil }
        if l == .chinese { return "\(year) 年 \(month) 月" }
        let names = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                     "October", "November", "December"]
        return "\(names[month - 1]) \(year)"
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
        guard l == .english else { return words.joined(separator: "、") }
        guard words.count > 1, let last = words.last else { return words.first ?? "" }
        return words.dropLast().joined(separator: ", ") + " and " + last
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
