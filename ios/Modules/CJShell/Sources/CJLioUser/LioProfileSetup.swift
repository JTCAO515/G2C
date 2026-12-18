import Foundation
import Observation
#if os(iOS)
import CJMessageHTTP
#endif

/// Build 101 (#1883): the setup steps after sign-in. `G2COnboardingProfileEnabled` in the build's Info.plist; off unless
/// it says YES, and off nothing reads or writes `/v4/me/profile`.
enum LioProfileSetupFeature {
    static let infoKey = "G2COnboardingProfileEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// What `GET /v4/me/profile` answers (contracts/me/ME-PROFILE-V1.md). The setup steps use the two required fields; the
/// rest is for the Me page. Needs are their codes only.
struct LioProfileRequired: Equatable, Sendable, Decodable {
    let preferredName: String?
    let birthYearMonth: String?
    var helpWith: [String] = []
    var needCodes: [String] = []
    var needsOther: String?
    var updatedAt: String?

    var isComplete: Bool { preferredName != nil && birthYearMonth != nil }

    enum CodingKeys: String, CodingKey {
        case version, preferredName = "preferred_name", birthYearMonth = "birth_year_month"
        case helpWith = "help_with", needs, needs_other, updatedAt = "updated_at"
    }

    private struct Ticked: Decodable { let code: String }

    init(preferredName: String?, birthYearMonth: String?) {
        self.preferredName = preferredName
        self.birthYearMonth = birthYearMonth
    }

    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        guard try values.decode(String.self, forKey: .version) == LioProfileSetupClient.version else {
            throw LioProfileFailure.unavailable
        }
        preferredName = try values.decode(String?.self, forKey: .preferredName)
        birthYearMonth = try values.decode(String?.self, forKey: .birthYearMonth)
        helpWith = try values.decode([String].self, forKey: .helpWith)
        needCodes = try values.decode([Ticked].self, forKey: .needs).map(\.code)
        needsOther = try values.decode(String?.self, forKey: .needs_other)
        updatedAt = try values.decode(String?.self, forKey: .updatedAt)
    }
}

/// The words on the steps that say what the answers are for. They follow privacy policy 1.7: stored and shown, not
/// used for recommendations and not sent to AI models.
enum LioProfileSetupCopy {
    static let birthReasonEnglish = "To check your age. We keep only the year and month, never show them to others, and you can change or delete them in Me."
    static let birthReasonChinese = "用于确认年龄。只存年月，不对外展示，可在「我的」里修改或删除。"
    /// What a tick agrees to. Changing it needs a new `LioProfileSetupClient.needsConsentTextVersion`.
    static let needsConsentEnglish = "Ticking one means you agree to Lio saving it. You can view, change and delete these in Me. They can reveal your health, your beliefs or who you travel with. Nothing unticked is saved."
    static let needsConsentChinese = "勾选即同意 Lio 保存这些，你可以在「我的」里查看、修改和删除。这些内容可能涉及你的健康、信仰或同行人。不勾就不存。"
    /// Shown under the consent text. It is not part of what a tick agrees to.
    static let notUsedInAnswersEnglish = "These are only saved in your account. Lio doesn’t use them when answering. For anything important, like allergies or foods you can’t eat, tell Lio directly in the chat."
    static let notUsedInAnswersChinese = "这些只保存在你的账号里，Lio 回答时不会用到。过敏、饮食禁忌等要紧的事，请在对话里直接告诉 Lio。"
}

enum LioProfileFailure: Error, Equatable {
    /// 404: the server has the feature off.
    case off
    /// 422 `under_min_age`: nothing was stored.
    case underMinAge(Int)
    /// 400 / 413 / 415: retrying the same request cannot help.
    case invalid
    /// No session, 401, 403, no answer, 5xx, or a reply this build cannot read.
    case unavailable
}

enum LioProfileHelp: String, CaseIterable, Sendable {
    case planTrip = "plan_trip", translate, payTransport = "pay_transport", food, emergency

    var english: String {
        switch self {
        case .planTrip: "Plan my trip"
        case .translate: "Translate and talk"
        case .payTransport: "Paying and getting around"
        case .food: "Food and drink"
        case .emergency: "Emergencies"
        }
    }

    var chinese: String {
        switch self {
        case .planTrip: "规划行程"
        case .translate: "翻译沟通"
        case .payTransport: "支付与交通"
        case .food: "吃喝推荐"
        case .emergency: "应急求助"
        }
    }
}

enum LioProfileNeed: String, CaseIterable, Sendable {
    case vegetarian, halal, allergy, reducedMobility = "reduced_mobility"
    case withChildren = "with_children", withSeniors = "with_seniors", other

    var english: String {
        switch self {
        case .vegetarian: "Vegetarian"
        case .halal: "Halal"
        case .allergy: "Allergies"
        case .reducedMobility: "Limited mobility"
        case .withChildren: "Travelling with children"
        case .withSeniors: "Travelling with older people"
        case .other: "Something else"
        }
    }

    var chinese: String {
        switch self {
        case .vegetarian: "素食"
        case .halal: "清真"
        case .allergy: "过敏"
        case .reducedMobility: "行动不便"
        case .withChildren: "带小孩"
        case .withSeniors: "带老人"
        case .other: "其他"
        }
    }
}

/// GET and PUT `/v4/me/profile` with the session's bearer. A request goes out only for the session it was built for,
/// and an answer that arrives after that session ended is dropped.
@MainActor public struct LioProfileSetupClient {
    typealias Exchange = @MainActor (URLRequest) async throws -> (Data, URLResponse)

    /// The signed-in account a client sends for. The setup steps restart when it changes.
    public struct Owner: Hashable, Sendable {
        let environment: UUID
        let account: UUID
        public init(environment: UUID, account: UUID) { self.environment = environment; self.account = account }
    }

    nonisolated static let version = "ME-PROFILE.1"
    /// The text shown under the needs on the third step. Change it with the text.
    nonisolated static let needsConsentTextVersion = "me-profile-text.2"
    static let maximumResponseBytes = 16_384

    let owner: Owner
    private let baseURL: URL
    private let isCurrent: @MainActor () -> Bool
    private let bearer: @MainActor () -> String?
    private let exchange: Exchange

    init(baseURL: URL, owner: Owner, isCurrent: @escaping @MainActor () -> Bool,
         bearer: @escaping @MainActor () -> String?, exchange: @escaping Exchange) {
        self.baseURL = baseURL
        self.owner = owner
        self.isCurrent = isCurrent
        self.bearer = bearer
        self.exchange = exchange
    }

    /// The PUT body: a key that is nil is left out, and the server leaves that field as it is. The keys are the
    /// contract's, spelled as case names.
    private struct Change: Encodable {
        var version = LioProfileSetupClient.version
        var preferred_name: String?
        var birth_year_month: String?
        var help_with: [String]?
        var needs: [String]?
        var needs_other: String?
        var consent_text_version: String?
        /// Sent as an explicit `null`, which is what deletes a field.
        var clearsName = false
        var clearsBirth = false
        var clearsOther = false

        enum CodingKeys: String, CodingKey {
            case version, preferred_name, birth_year_month, help_with, needs, needs_other, consent_text_version
        }

        func encode(to encoder: Encoder) throws {
            var out = encoder.container(keyedBy: CodingKeys.self)
            try out.encode(version, forKey: .version)
            if clearsName { try out.encodeNil(forKey: .preferred_name) }
            else { try out.encodeIfPresent(preferred_name, forKey: .preferred_name) }
            if clearsBirth { try out.encodeNil(forKey: .birth_year_month) }
            else { try out.encodeIfPresent(birth_year_month, forKey: .birth_year_month) }
            try out.encodeIfPresent(help_with, forKey: .help_with)
            try out.encodeIfPresent(needs, forKey: .needs)
            if clearsOther { try out.encodeNil(forKey: .needs_other) }
            else { try out.encodeIfPresent(needs_other, forKey: .needs_other) }
            try out.encodeIfPresent(consent_text_version, forKey: .consent_text_version)
        }
    }

    func read() async throws -> LioProfileRequired { try await send(nil) }

    func saveRequired(name: String, birthYearMonth: String) async throws -> LioProfileRequired {
        try await send(Change(preferred_name: name, birth_year_month: birthYearMonth))
    }

    /// Changing one of the two on the Me page: the other stays as it is, stored or not.
    func saveName(_ name: String) async throws -> LioProfileRequired {
        try await send(Change(preferred_name: name))
    }

    func saveBirthYearMonth(_ value: String) async throws -> LioProfileRequired {
        try await send(Change(birth_year_month: value))
    }

    func deleteName() async throws -> LioProfileRequired {
        try await send(Change(clearsName: true))
    }

    func deleteBirthYearMonth() async throws -> LioProfileRequired {
        try await send(Change(clearsBirth: true))
    }

    /// Deleting on the Me page: each list given replaces the stored one with what remains. No consent text version goes
    /// with it, so the server refuses the request if it would add a need.
    func remove(keepingHelp: [String]? = nil, keepingNeeds: [String]? = nil,
                clearingOther: Bool = false) async throws -> LioProfileRequired {
        guard keepingHelp != nil || keepingNeeds != nil || clearingOther else { throw LioProfileFailure.invalid }
        return try await send(Change(help_with: keepingHelp, needs: keepingNeeds, clearsOther: clearingOther))
    }

    /// Saving the Me page's edit page (#3375): one request with only what differs between `shown` and `wanted`. Lists
    /// are replaced whole, so they are worked out from what is stored now: what the traveller took out goes, what they
    /// put in is added, and anything changed elsewhere since the page opened is left as it is. A newly ticked need or
    /// new words go with the consent text version the page showed; a request that adds neither carries none.
    func saveEdit(shown: LioMeProfile, wanted: LioMeProfile) async throws -> LioProfileRequired {
        let stored = try await checkedProfile(from: shown, to: wanted)
        var body = Change()
        if wanted.preferredName != shown.preferredName, wanted.preferredName != stored.preferredName {
            if let name = wanted.preferredName { body.preferred_name = name } else { body.clearsName = true }
        }
        if wanted.birthYearMonth != shown.birthYearMonth, wanted.birthYearMonth != stored.birthYearMonth {
            if let value = wanted.birthYearMonth { body.birth_year_month = value } else { body.clearsBirth = true }
        }
        func merged(_ held: [String], _ before: [String], _ after: [String]) -> [String] {
            let removed = Set(before).subtracting(after)
            let kept = held.filter { !removed.contains($0) }
            return kept + after.filter { !before.contains($0) && !kept.contains($0) }
        }
        let help = merged(stored.helpWith, shown.helpWith, wanted.helpWith)
        if help != stored.helpWith { body.help_with = help }
        let ticks = merged(stored.needCodes, shown.needs, wanted.needs)
        let hasOther = ticks.contains("other")
        var newWords: String?
        if wanted.needsOther != shown.needsOther, hasOther {
            if let words = wanted.needsOther { if words != stored.needsOther { newWords = words } }
            else if stored.needsOther != nil { body.clearsOther = true }
        }
        let adds = !Set(ticks).subtracting(stored.needCodes).isEmpty || newWords != nil
        if ticks != stored.needCodes || newWords != nil {
            body.needs = ticks
            body.needs_other = newWords
            if adds { body.consent_text_version = Self.needsConsentTextVersion }
        }
        let touches = body.preferred_name != nil || body.clearsName || body.birth_year_month != nil || body.clearsBirth
            || body.help_with != nil || body.needs != nil || body.clearsOther
        guard touches else { return stored }
        return try await send(body)
    }

    /// What the third step leaves ticked, against what `stored` already holds: a list that differs is sent whole, so an
    /// unticked item is deleted, and codes this build does not know are kept. Needs go with the consent text version
    /// the traveler saw.
    func saveOptional(help: Set<LioProfileHelp>, needs: Set<LioProfileNeed>, other: String,
                      stored: LioProfileRequired) async throws {
        func codes<Code: RawRepresentable & CaseIterable & Hashable>(_ ticked: Set<Code>, _ held: [String]) -> [String]
            where Code.RawValue == String {
            Code.allCases.filter(ticked.contains).map(\.rawValue) + held.filter { Code(rawValue: $0) == nil }
        }
        var body = Change()
        let helpCodes = codes(help, stored.helpWith)
        if Set(helpCodes) != Set(stored.helpWith) { body.help_with = helpCodes }
        let needCodes = codes(needs, stored.needCodes)
        let words = other.trimmingCharacters(in: .whitespacesAndNewlines)
        let newWords = needs.contains(.other) && !words.isEmpty && words != stored.needsOther
        body.clearsOther = needs.contains(.other) && words.isEmpty && stored.needsOther != nil
        if Set(needCodes) != Set(stored.needCodes) || newWords {
            body.needs = needCodes
            if !needCodes.isEmpty { body.consent_text_version = Self.needsConsentTextVersion }
            if newWords { body.needs_other = words }
        }
        guard body.help_with != nil || body.needs != nil || body.clearsOther else { return }
        _ = try await send(body)
    }

    private func response(path: String, body: Change?) async throws -> (Data, HTTPURLResponse) {
        try Task.checkCancellation()
        guard isCurrent(), let token = bearer(), !token.isEmpty else { throw LioProfileFailure.unavailable }
        let url = baseURL.appending(path: path)
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = body == nil ? "GET" : "PUT"
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        if let body {
            request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(body)
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await exchange(request)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            try requireCurrentSession()
            throw LioProfileFailure.unavailable
        }
        try requireCurrentSession()
        guard let http = response as? HTTPURLResponse, http.url == url, data.count <= Self.maximumResponseBytes else {
            throw LioProfileFailure.unavailable
        }
        return (data, http)
    }

    /// Same account and session fence as the profile. Never an input to the write API.
    func readMemoryUpdate() async throws -> Date? {
        let (data, http) = try await response(path: "v4/me/memory-updates", body: nil)
        if http.statusCode == 404 { return nil }
        guard http.statusCode == 200, http.value(forHTTPHeaderField: "Cache-Control") == "no-store",
              let trace = http.value(forHTTPHeaderField: "X-Request-ID") else { throw LioProfileFailure.unavailable }
        return try LioMeMemoryUpdate.decode(data, requestID: trace)
    }

    private func send(_ body: Change?) async throws -> LioProfileRequired {
        let (data, http) = try await response(path: "v4/me/profile", body: body)
        switch http.statusCode {
        case 200:
            do { return try JSONDecoder().decode(LioProfileRequired.self, from: data) } catch { throw LioProfileFailure.unavailable }
        case 404: throw LioProfileFailure.off
        case 422:
            struct Refusal: Decodable {
                let failure: String
                let minAge: Int
                enum CodingKeys: String, CodingKey { case failure, minAge = "min_age" }
            }
            guard let refusal = try? JSONDecoder().decode(Refusal.self, from: data), refusal.failure == "under_min_age" else {
                throw LioProfileFailure.unavailable
            }
            throw LioProfileFailure.underMinAge(refusal.minAge)
        case 400, 413, 415: throw LioProfileFailure.invalid
        default: throw LioProfileFailure.unavailable
        }
    }

    private func requireCurrentSession() throws {
        try Task.checkCancellation()
        guard isCurrent() else { throw CancellationError() }
    }
}

#if os(iOS)
extension LioProfileSetupClient {
    /// nil unless the endpoint allows the beta and `G2COnboardingProfileEnabled` is on.
    public static func internalBeta(endpoint: MessageEndpoint, owner: Owner, isCurrent: @escaping @MainActor () -> Bool,
                                    bearer: @escaping @MainActor () -> String?) -> LioProfileSetupClient? {
        guard endpoint.allowsDemoBetaActivation, LioProfileSetupFeature.enabledInBuild else { return nil }
        return LioProfileSetupClient(baseURL: endpoint.url, owner: owner, isCurrent: isCurrent, bearer: bearer) { request in
            let policy = URLSessionConfiguration.ephemeral
            policy.timeoutIntervalForResource = 20
            policy.urlCache = nil
            policy.httpCookieStorage = nil
            policy.urlCredentialStorage = nil
            let delegate = LioRelayNoRedirect(bodyLength: request.httpBody?.count ?? 0, uploadFinished: nil)
            let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (stream, response) = try await session.bytes(for: request)
            guard response.expectedContentLength <= Self.maximumResponseBytes else { throw LioProfileFailure.unavailable }
            var body = Data()
            for try await byte in stream {
                guard body.count < Self.maximumResponseBytes else { throw LioProfileFailure.unavailable }
                body.append(byte)
            }
            return (body, response)
        }
    }
}
#endif

/// The state of the three steps for one signed-in account. Nothing is kept on the device: whether to ask is what the
/// server's profile says, asked once per account and process.
@MainActor @Observable
final class LioProfileSetupModel {
    enum Step: Int, Equatable { case name = 1, birth, help }
    enum Problem: Equatable { case underMinAge(Int), invalid, unavailable }

    private(set) var step: Step?
    private(set) var busy = false
    private(set) var problem: Problem?
    var name = ""
    var year: Int?
    var month: Int?
    var help: Set<LioProfileHelp> = []
    var needs: Set<LioProfileNeed> = []
    var other = "" {
        didSet {
            // The server counts Unicode code points.
            let scalars = other.unicodeScalars
            if scalars.count > 60 { other = String(String.UnicodeScalarView(scalars.prefix(60))) }
        }
    }

    /// The preset avatar row on the first step (#3378): shown only once the avatar service answered for this account.
    private(set) var avatarOffered = false
    var avatar: LioAvatarPreset?
    @ObservationIgnored private var storedAvatar: LioAvatarPreset?
    @ObservationIgnored private var avatars: LioAvatarClient?
    // Me and setup share one write fence. The optional save can outlive the setup steps.
    let avatarModel = LioMeAvatarModel()
    var avatarNotice: LioMeAvatarModel.Notice?
    @ObservationIgnored private(set) var avatarSave: Task<Void, Never>?

    /// The profile as it was read when the steps came up.
    private var stored = LioProfileRequired(preferredName: nil, birthYearMonth: nil)
    @ObservationIgnored private var client: LioProfileSetupClient?
    @ObservationIgnored private var owner: LioProfileSetupClient.Owner?
    @ObservationIgnored private var settled = false
    /// Bumped on every account change, so an answer for the previous account changes nothing.
    @ObservationIgnored private var generation = 0

    var isPresenting: Bool { step != nil }

    func avatarNotice(for current: LioProfileSetupClient.Owner?) -> LioMeAvatarModel.Notice? {
        guard let current, current == owner else { return nil }
        return avatarNotice
    }

    /// Called whenever the session becomes usable. A read that fails shows nothing and is tried again next time.
    func check(with client: LioProfileSetupClient?, avatars: LioAvatarClient? = nil) async {
        guard !Task.isCancelled else { return }
        let incoming = avatars?.owner == client?.owner ? avatars : nil
        if client?.owner != owner { reset(keeping: incoming?.sessionID) }
        let avatarChanged = incoming?.sessionID != self.avatars?.sessionID
        self.avatars = incoming
        owner = client?.owner
        self.client = client
        if avatarChanged, let incoming, avatarSave != nil, avatarModel.busy {
            // Retire the old PUT. A new session can establish only the current value.
            let asked = generation
            await avatarModel.load(incoming)
            guard generation == asked, self.avatars?.sessionID == incoming.sessionID else { return }
            avatarNotice = avatarModel.notice
            return
        }
        if avatarChanged, step == .name, !avatarOffered {
            await offerAvatar(generation)
            return
        }
        guard let client, !settled, step == nil else { return }
        let asked = generation
        do {
            let profile = try await client.read()
            guard generation == asked, step == nil else { return }
            settled = true
            guard !profile.isComplete else { return }
            stored = profile
            name = profile.preferredName ?? ""
            // The third step replaces each list it sends, so what is already stored starts ticked.
            help = Set(profile.helpWith.compactMap(LioProfileHelp.init(rawValue:)))
            needs = Set(profile.needCodes.compactMap(LioProfileNeed.init(rawValue:)))
            other = profile.needsOther ?? ""
            if let parts = profile.birthYearMonth?.split(separator: "-"), parts.count == 2 {
                year = Int(parts[0])
                month = Int(parts[1])
            }
            step = .name
            await offerAvatar(asked)
        } catch LioProfileFailure.off {
            if generation == asked { settled = true }
        } catch {
            // Offline or a server problem: the traveler goes on using the app.
        }
    }

    private func offerAvatar(_ asked: Int) async {
        guard let avatars else { return }
        await avatarModel.load(avatars)
        guard generation == asked, step == .name, avatarModel.sessionID == avatars.sessionID else { return }
        guard avatarModel.available, !avatarModel.failed else {
            avatarNotice = avatarModel.notice
            return
        }
        storedAvatar = avatarModel.selected
        avatar = storedAvatar
        avatarOffered = true
    }

    private func saveAvatar() {
        let chosen = avatar
        let previous = storedAvatar
        guard avatarOffered, chosen != previous else { return }
        guard let avatars else { avatarNotice = .disabled; return }
        let asked = generation
        avatarSave = Task { [weak self] in
            guard let self, generation == asked else { return }
            defer { if generation == asked { avatarSave = nil } }
            // Keep the choice across reconnects. Only an explicit Continue reaches this point.
            guard self.avatars?.sessionID == avatars.sessionID else { avatarNotice = .readFailed; return }
            if avatarModel.sessionID != avatars.sessionID {
                await avatarModel.load(avatars)
            }
            guard generation == asked else { return }
            guard self.avatars?.sessionID == avatars.sessionID, avatarModel.sessionID == avatars.sessionID,
                  avatarModel.available, !avatarModel.failed else {
                avatarNotice = avatarModel.notice ?? .readFailed
                return
            }
            if avatarModel.selected == chosen { return }
            guard avatarModel.selected == previous else {
                avatarNotice = .currentDiffers
                return
            }
            let saved = await avatarModel.choose(chosen)
            guard generation == asked, self.avatars?.sessionID == avatars.sessionID else { return }
            if !saved { avatarNotice = avatarModel.notice ?? .unconfirmed }
        }
    }

    private func clearAvatar() {
        avatarOffered = false
        avatar = nil
        storedAvatar = nil
    }

    private func reset(keeping sessionID: UUID?) {
        generation += 1
        avatarSave?.cancel()
        // Me can finish loading the incoming session before the setup host starts.
        if sessionID == nil || avatarModel.sessionID != sessionID { avatarModel.reset() }
        avatarNotice = nil
        avatarSave = nil
        clearAvatar()
        settled = false
        step = nil
        busy = false
        problem = nil
        stored = LioProfileRequired(preferredName: nil, birthYearMonth: nil)
        name = ""; year = nil; month = nil; help = []; needs = []; other = ""
    }

    var trimmedName: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }

    var canContinue: Bool {
        guard !busy else { return false }
        switch step {
        case .name: return (1...30).contains(trimmedName.unicodeScalars.count)
        case .birth: return year != nil && month != nil
        // With something already stored, finishing with nothing ticked is how it is deleted here.
        case .help: return !help.isEmpty || !needs.isEmpty || !stored.helpWith.isEmpty || !stored.needCodes.isEmpty
        case nil: return false
        }
    }

    func back() {
        guard !busy, step == .birth else { return }
        problem = nil
        step = .name
    }

    func birthChanged() { problem = nil }

    func advance() async {
        guard canContinue, let client, let current = step else { return }
        problem = nil
        if current == .name { step = .birth; return }
        let asked = generation
        busy = true
        defer { if generation == asked { busy = false } }
        do {
            if current == .birth, let year, let month {
                _ = try await client.saveRequired(name: trimmedName,
                                                  birthYearMonth: String(format: "%04d-%02d", year, month))
                guard generation == asked else { return }
                saveAvatar()
                step = .help
            } else if current == .help {
                try await client.saveOptional(help: help, needs: needs, other: other, stored: stored)
                guard generation == asked else { return }
                finish()
            }
        } catch is CancellationError {
        } catch {
            guard generation == asked else { return }
            switch error as? LioProfileFailure {
            case .off: finish()
            case .underMinAge(let age): problem = .underMinAge(age)
            case .invalid: problem = .invalid
            default: problem = .unavailable
            }
        }
    }

    /// The third step's "Maybe later": nothing is sent. On the second step it is offered only after the server could not
    /// be reached, so a traveler is never locked out of the app; they are asked again the next time the app opens.
    func later() {
        guard !busy, step == .help || (step == .birth && problem == .unavailable) else { return }
        finish()
    }

    private func finish() {
        clearAvatar()
        step = nil
        problem = nil
        settled = true
        // Nothing the traveler typed or ticked stays in memory once the steps are over.
        stored = LioProfileRequired(preferredName: nil, birthYearMonth: nil)
        name = ""; year = nil; month = nil; help = []; needs = []; other = ""
    }

    #if DEBUG
    func preview(_ step: Step) {
        self.step = step
        if step != .name { name = "Anna" }
        if step == .birth { year = 1994; month = 7 }
        if step == .help { help = [.planTrip, .food]; needs = [.halal, .other]; other = "Ground floor rooms, please" }
    }
    #endif
}
