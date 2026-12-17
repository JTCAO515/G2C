import Foundation
#if os(iOS)
import CJMessageHTTP
#endif

/// A-8 (#2852): a record as the server sends it (TRIP-REMINDERS.1 `triggers`). Only what the phone uses is checked;
/// free text is never part of a record.
extension LioReminderTrigger {
    /// nil when the record is not one this build can read whole (another version, a kind it does not know, a field
    /// missing or of the wrong shape, a `dedupe_key` that is not its own): such a record is left out, never guessed at.
    init?(record object: Any) {
        guard let record = object as? [String: Any], record["version"] as? String == Self.version,
              let kind = record["kind"] as? String, LioReminderKind.allCases.contains(where: { $0.key == kind }),
              let subject = record["subject"] as? [String: Any], let key = subject["key"] as? String, !key.isEmpty,
              let day = record["day"] as? String, LioAttractionBookingRule.day(day) != nil,
              let expires = (record["expires_at"] as? String).flatMap(Self.time),
              let dedupe = record["dedupe_key"] as? String, let actions = record["proposal"] as? [String] else { return nil }
        let base = "\(kind):\(key):\(day)"
        let variant: String?
        if dedupe == base { variant = nil }
        else if dedupe.hasPrefix(base + ":"), dedupe.count > base.count + 1 { variant = String(dedupe.dropFirst(base.count + 1)) }
        else { return nil }
        let fire: Date?
        switch record["fire_at"] {
        case is NSNull, nil: fire = nil
        case let text as String: guard let time = Self.time(text) else { return nil }; fire = time
        default: return nil
        }
        var facts: [String: Fact] = [:]
        for (name, value) in record["facts"] as? [String: Any] ?? [:] {
            if let text = value as? String { facts[name] = .text(text) }
            else if let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() { facts[name] = .number(number.intValue) }
        }
        let sources: [Source] = (record["sources"] as? [[String: Any]] ?? []).compactMap { source in
            guard let title = source["title"] as? String, let url = source["url"] as? String,
                  URL(string: url)?.scheme == "https", let checked = source["checked_at"] as? String else { return nil }
            return Source(title: title, url: url, checkedAt: checked)
        }
        self.init(kind: kind, tripID: subject["trip_id"] as? String, itemID: subject["item_id"] as? String, key: key,
                  day: day, variant: variant, fireAt: fire, expiresAt: expires, level: record["level"] as? String ?? "",
                  facts: facts, sources: sources, proposal: actions)
        if reminderKind == .lastService, !validLastService { return nil }
    }

    /// A-3: a late trip without timetable data is a warning only. Never take a supplied fire time or
    /// "set_reminder" as evidence of a verified service.
    private var validLastService: Bool {
        let calendar = LioAttractionBookingRule.calendar
        guard let visit = LioTripDay(day), facts["day"] == .text(day),
              case .text(let departure)? = facts["planned_departure"],
              proposal.allSatisfy({ ["review_change", "dismiss", "mute_kind", "set_reminder"].contains($0) })
        else { return false }
        let planned = LioReminderTrigger.instantText(expiresAt)
        let date = LioTripDay(date: expiresAt, timeZone: calendar.timeZone)
        guard departure == String(planned.dropFirst(11).prefix(5)),
              date == visit || (date == visit.adding(days: 1) && departure < "04:00") else { return false }
        if variant == "unverified" {
            return facts["last_departure"] == nil && fireAt == nil && !offersReminder
        }
        guard variant == nil, !sources.isEmpty, lastServiceTime != nil else { return false }
        guard let fireAt else { return !offersReminder }
        return offersReminder && fireAt < expiresAt && fireAt == Self.time("\(day)T16:00:00+08:00")
    }

    /// The timetable's post-midnight services belong to the next calendar date (A-3).
    var lastServiceTime: Date? {
        guard case .text(let clock)? = facts["last_departure"], let visit = LioTripDay(day),
              clock.wholeMatch(of: /([01][0-9]|2[0-3]):[0-5][0-9]/) != nil else { return nil }
        let date = clock < "04:00" ? visit.adding(days: 1) : visit
        return Self.time("\(date)T\(clock):00+08:00")
    }

    static func time(_ text: String) -> Date? {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime]
        return format.date(from: text)
    }

    var reminderKind: LioReminderKind? { LioReminderKind.allCases.first { $0.key == kind } }

    /// Booking release: when tickets open, when the rule says (`facts.opens_at`).
    var opensAt: Date? {
        if case .text(let text)? = facts["opens_at"] { return Self.time(text) }
        return nil
    }

    /// The sight the record is about, from the phone's own copy of the booking rules (for its names).
    var rule: LioAttractionBookingRule? { LioAttractionBookingRule.all.first { $0.id == key } }

    var offersReminder: Bool { proposal.contains("set_reminder") }
}

/// A-7 (#2851): a card's words as the server wrote them (TRIP-REMINDERS.2 `text`): the template's, or the template's
/// with a model-written closing sentence that passed the server's check. Buttons are always the App's own.
struct LioReminderServerText: Equatable, Sendable {
    let language: String
    let title: String
    let body: String

    init?(record object: Any) {
        guard let record = object as? [String: Any], let text = record["text"] as? [String: Any],
              let language = text["language"] as? String, ["zh", "en"].contains(language),
              let title = text["title"] as? String, let body = text["body"] as? String,
              !title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, !title.contains(where: \.isNewline),
              !body.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              title.unicodeScalars.count <= (language == "zh" ? 30 : 80),
              body.unicodeScalars.count <= (language == "zh" ? 140 : 320),
              let by = text["by"] as? String, ["template", "model"].contains(by) else { return nil }
        self.language = language
        self.title = title
        self.body = body
    }

    static func code(_ language: LioLanguage) -> String { language.text("en", "zh") }
}

/// Behind `G2CReminderModelTextEnabled` (off unless the build says YES): off, the App asks for TRIP-REMINDERS.1 only
/// and every card keeps the App's own words.
enum LioReminderModelText {
    static let infoKey = "G2CReminderModelTextEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// The reply of `GET /v1/trip-reminders` (TRIP-REMINDERS.1, or .2 when the request asked for it).
struct LioTripRemindersReply: Equatable, Sendable {
    /// .2 only: the server's words by the record's `dedupeKey`. Empty for a .1 reply.
    var texts: [String: LioReminderServerText] = [:]
    let tripID: String
    /// nil: not this account's trip, or no such trip; then there are no triggers.
    let tripVersion: Int64?
    let triggers: [LioReminderTrigger]

    static let version = "TRIP-REMINDERS.1"
    static let wordedVersion = "TRIP-REMINDERS.2"

    /// `worded`: the request asked for .2. A server whose words switch is off still answers it in .1.
    init?(_ data: Data, tripID: String, worded: Bool = false) {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let answered = object["version"] as? String,
              answered == Self.version || (worded && answered == Self.wordedVersion),
              object["trip_id"] as? String == tripID,
              let triggers = object["triggers"] as? [Any] else { return nil }
        let version: Int64?
        switch object["trip_version"] {
        case is NSNull, nil: version = nil
        case let number as NSNumber where CFGetTypeID(number) != CFBooleanGetTypeID(): version = number.int64Value
        default: return nil
        }
        self.tripID = tripID
        tripVersion = version
        // Records for another trip are not this trip's (the route never sends them; a reply that did is not trusted).
        self.triggers = version == nil ? [] : triggers.compactMap { LioReminderTrigger(record: $0) }.filter { $0.tripID == tripID }
        guard version != nil, answered == Self.wordedVersion else { return }
        for record in triggers {
            guard let trigger = LioReminderTrigger(record: record), trigger.tripID == tripID,
                  let text = LioReminderServerText(record: record) else { continue }
            texts[trigger.dedupeKey] = text
        }
    }
}

/// `GET /v1/trip-reminders` with the session's bearer. Nothing here retries or schedules: the caller decides.
@MainActor public struct LioTripReminderClient {
    typealias Exchange = @MainActor (URLRequest) async throws -> (Data, URLResponse)

    enum Outcome: Equatable, Sendable {
        case read(LioTripRemindersReply)
        /// 404: the server's switch is off (or the route is unknown). The same as "the server has no reminders".
        case off
        /// No answer, 503, or a reply this build cannot read: keep what was scheduled from the last read.
        case keep
        /// 401: the usual sign-in flow; nothing changes here.
        case signInRequired
        /// 400: this build formed a bad request; not retried.
        case invalid
        /// Every kind is off: nothing is asked (the contract says not to send).
        case nothingEnabled
    }

    static let maximumResponseBytes = 256 * 1024
    private let baseURL: URL
    private let isCurrent: @MainActor () -> Bool
    private let bearer: @MainActor () -> String?
    private let exchange: Exchange
    /// A-7 (#2851): ask for the cards' words too. Off, the request is exactly the .1 one.
    var asksForWords = false

    /// Whether the session this client was made for is still the signed-in one.
    @MainActor var isCurrentSession: Bool { isCurrent() }

    init(baseURL: URL, isCurrent: @escaping @MainActor () -> Bool, bearer: @escaping @MainActor () -> String?,
         exchange: @escaping Exchange) {
        self.baseURL = baseURL
        self.isCurrent = isCurrent
        self.bearer = bearer
        self.exchange = exchange
    }

    /// The query's `kinds`: the kinds on at all, once each, comma-separated, in the contract's order.
    static func kindsParameter(_ kinds: [LioReminderKind]) -> String {
        LioReminderKind.allCases.filter(kinds.contains).map(\.key).joined(separator: ",")
    }

    func read(tripID: String, kinds: [LioReminderKind], language: LioLanguage? = nil) async -> Outcome {
        guard !kinds.isEmpty else { return .nothingEnabled }
        guard !tripID.isEmpty, isCurrent(), let token = bearer(), !token.isEmpty else { return .signInRequired }
        var url = baseURL.appending(path: "v1/trip-reminders")
        url.append(queryItems: [URLQueryItem(name: "trip_id", value: tripID),
                                URLQueryItem(name: "kinds", value: Self.kindsParameter(kinds))])
        let worded = asksForWords && language != nil
        if worded, let language {
            url.append(queryItems: [URLQueryItem(name: "version", value: LioTripRemindersReply.wordedVersion),
                                    URLQueryItem(name: "language", value: LioReminderServerText.code(language))])
        }
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.httpMethod = "GET"
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        guard let (data, response) = try? await exchange(request), isCurrent(),
              let http = response as? HTTPURLResponse, http.url == url, data.count <= Self.maximumResponseBytes
        else { return .keep }
        switch http.statusCode {
        case 200: return LioTripRemindersReply(data, tripID: tripID, worded: worded).map(Outcome.read) ?? .keep
        case 404: return .off
        case 401: return .signInRequired
        case 400: return .invalid
        default: return .keep
        }
    }
}

extension LioTripReminderClient {
    /// The client a host gets: none while `G2CRemindersEnabled` is off or the endpoint is not the beta's (the route is
    /// registered for demo accounts only). Without one the home mounts no refresh, so nothing asks the route.
    static func gated(enabled: Bool, allowsBeta: Bool, make: () -> LioTripReminderClient) -> LioTripReminderClient? {
        enabled && allowsBeta ? make() : nil
    }
}

#if os(iOS)
extension LioTripReminderClient {
    public static func internalBeta(endpoint: MessageEndpoint, enabled: Bool = LioReminderFeature.enabledInBuild,
                                    isCurrent: @escaping @MainActor () -> Bool,
                                    bearer: @escaping @MainActor () -> String?) -> LioTripReminderClient? {
        gated(enabled: enabled, allowsBeta: endpoint.allowsDemoBetaActivation) {
            var client = LioTripReminderClient(baseURL: endpoint.url, isCurrent: isCurrent, bearer: bearer) { request in
                let policy = URLSessionConfiguration.ephemeral
                policy.timeoutIntervalForResource = 30
                policy.urlCache = nil
                policy.httpCookieStorage = nil
                policy.urlCredentialStorage = nil
                let delegate = LioRelayNoRedirect(bodyLength: 0, uploadFinished: nil)
                let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
                defer { session.invalidateAndCancel() }
                let (stream, response) = try await session.bytes(for: request)
                let limit = min(endpoint.maximumResponseBytes, Self.maximumResponseBytes)
                guard response.expectedContentLength <= limit else { throw URLError(.dataLengthExceedsMaximum) }
                var body = Data()
                for try await byte in stream {
                    guard body.count < limit else { throw URLError(.dataLengthExceedsMaximum) }
                    body.append(byte)
                }
                return (body, response)
            }
            client.asksForWords = LioReminderModelText.enabledInBuild
            return client
        }
    }
}
#endif
