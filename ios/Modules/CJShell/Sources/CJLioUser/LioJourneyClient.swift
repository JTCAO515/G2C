import CJTripClient
import Foundation
#if os(iOS)
import CJMessageHTTP
#endif

/// Why a JOURNEY@1 request got no answer the App can act on (contracts/journey/V1.md 5.1).
enum LioJourneyFailure: Error, Equatable {
    case signInRequired
    /// 403: the token was refused, or the account is not on the new-link list.
    case denied
    /// 400 `invalid_request` / 413 / 415, or a request this build could not form: a program error, never retried.
    case invalidRequest
    /// 400 `dependency_missing` (4.2): a chosen op needs an op that was not chosen.
    case dependencyMissing
    /// 404 `unknown_action` (4.3): no such action, which does not prove the original never wrote.
    case unknownAction
    /// 404 `unknown_journey` (2.1): no ended historical journey with that id in this account.
    case unknownJourney
    /// 503 `busy`: nothing was written; the same request may be sent again after `Retry-After`.
    case busy
    /// 409 `already_imported` (4.5): this journey already recorded device import consent under another action id.
    case alreadyImported
    /// No answer (offline, timed out), 503 `unavailable`, or a reply this build cannot read. For a write the
    /// outcome is unknown: reconcile by the same id.
    case unavailable
    /// The signed-in account changed before the request was sent: nothing was sent for the previous account.
    case accountChanged
}

/// The JOURNEY@1 routes, with the session's bearer. Nothing here retries or decides: `LioJourneyStore` does.
/// Built only while `G2CJourneyEnabled` is on (`internalBeta`); off, nothing reads or writes `/v1/journey`.
@MainActor public struct LioJourneyClient {
    typealias Exchange = @MainActor (URLRequest) async throws -> (Data, URLResponse)

    /// The signed-in account a client sends for: one host session's client and the next one's (a resume, a retry)
    /// have the same owner. nil when the builder does not say (tests); such a client's journey is never carried over.
    public struct Owner: Hashable, Sendable {
        let environment: UUID
        let account: UUID
        public init(environment: UUID, account: UUID) { self.environment = environment; self.account = account }
    }

    static let maximumResponseBytes = JourneyV1.maximumResponseBytes
    let owner: Owner?
    private let baseURL: URL
    private let isCurrent: @MainActor () -> Bool
    private let bearer: @MainActor () -> String?
    private let exchange: Exchange

    init(baseURL: URL, owner: Owner? = nil, isCurrent: @escaping @MainActor () -> Bool,
         bearer: @escaping @MainActor () -> String?, exchange: @escaping Exchange) {
        self.owner = owner
        self.baseURL = baseURL
        self.isCurrent = isCurrent
        self.bearer = bearer
        self.exchange = exchange
    }

    func read() async throws -> JourneyV1.Snapshot {
        try decode(await send("GET", "v1/journey"), JourneyV1.snapshot)
    }

    /// 2.1 (P11/R09): read-only snapshot of an ended journey by `journey_id` without affecting any active journey.
    func history(journeyID: String) async throws -> JourneyV1.Snapshot {
        guard JourneyV1.validHistoryJourneyID(journeyID) else { throw LioJourneyFailure.invalidRequest }
        return try decode(await send("GET", "v1/journey/history/" + journeyID), JourneyV1.snapshot)
    }

    /// 4.0: the active journey, created (by the traveler) when there is none. Safe to send again.
    func ensure() async throws -> JourneyV1.Snapshot {
        try decode(await send("POST", "v1/journey/ensure", body: Data("{}".utf8)), JourneyV1.snapshot)
    }

    func apply(_ body: Data) async throws -> JourneyV1.WriteResult { try await write("v1/journey/ops", body) }

    func confirmation(_ body: Data) async throws -> JourneyV1.ConfirmationReply {
        try decode(await send("POST", "v1/journey/proposals/confirmation", body: body), JourneyV1.confirmation)
    }

    func accept(_ body: Data) async throws -> JourneyV1.WriteResult { try await write("v1/journey/proposals/accept", body) }
    func decline(_ body: Data) async throws -> JourneyV1.WriteResult { try await write("v1/journey/proposals/decline", body) }
    func undo(_ body: Data) async throws -> JourneyV1.WriteResult { try await write("v1/journey/undo", body) }
    func end(_ body: Data) async throws -> JourneyV1.WriteResult { try await write("v1/journey/end", body) }
    /// 4.5: record explicit consent and optionally import NEEDS trip details in one transaction.
    func deviceImport(_ body: Data) async throws -> JourneyV1.WriteResult {
        try await write("v1/journey/device-import", body)
    }

    /// 4.3: the result of an earlier write, by its id.
    func action(_ id: String) async throws -> JourneyV1.WriteResult {
        guard id.hasPrefix("app-"), id.utf8.count <= 128 else { throw LioJourneyFailure.invalidRequest }
        return try decode(await send("GET", "v1/journey/actions", query: id), JourneyV1.writeResult)
    }

    private func write(_ path: String, _ body: Data) async throws -> JourneyV1.WriteResult {
        try decode(await send("POST", path, body: body), JourneyV1.writeResult)
    }

    private func decode<T>(_ body: Data, _ read: (Data) throws -> T) throws -> T {
        do { return try read(body) } catch { throw LioJourneyFailure.unavailable }
    }

    private func send(_ method: String, _ path: String, body: Data? = nil, query: String? = nil) async throws -> Data {
        try Task.checkCancellation()
        guard isCurrent(), let token = bearer(), !token.isEmpty else { throw LioJourneyFailure.signInRequired }
        guard (body?.count ?? 0) <= JourneyV1.maximumRequestBytes else { throw LioJourneyFailure.invalidRequest }
        var url = baseURL.appending(path: path)
        if let query { url.append(queryItems: [URLQueryItem(name: "id", value: query)]) }
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.httpMethod = method
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        if let body {
            request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            request.httpBody = body
        }

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await exchange(request)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            try requireCurrentSession()
            throw LioJourneyFailure.unavailable
        }
        try requireCurrentSession()
        guard let http = response as? HTTPURLResponse, http.url == url, data.count <= Self.maximumResponseBytes else {
            throw LioJourneyFailure.unavailable
        }
        guard http.statusCode != 200 else { return data }
        switch (http.statusCode, JourneyV1.failureCode(data)) {
        case (401, _): throw LioJourneyFailure.signInRequired
        case (403, _): throw LioJourneyFailure.denied
        case (400, .dependencyMissing): throw LioJourneyFailure.dependencyMissing
        case (400, _), (413, _), (415, _): throw LioJourneyFailure.invalidRequest
        case (404, .unknownAction): throw LioJourneyFailure.unknownAction
        case (404, .unknownJourney): throw LioJourneyFailure.unknownJourney
        case (409, _): throw LioJourneyFailure.alreadyImported
        case (503, .busy): throw LioJourneyFailure.busy
        default: throw LioJourneyFailure.unavailable
        }
    }

    private func requireCurrentSession() throws {
        try Task.checkCancellation()
        guard isCurrent() else { throw CancellationError() }
    }
}

/// #2644 P4-g2: `G2CJourneyEnabled` in the build's Info.plist; off unless it says YES. Off, the trip home, the tools'
/// travel profile and every other page keep their current sources, exactly as before, and nothing reads
/// `/v1/journey`.
///
/// Turn it on only with the new chat link (P4-f, server `CJ_JOURNEY` on) for the same accounts: on, the trip home no
/// longer lists the server's other trips (#2297), so a trip the old chat saves shows under "All trips" only.
enum LioJourneyFeature {
    static let infoKey = "G2CJourneyEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

#if os(iOS)
extension LioJourneyClient {
    /// nil unless the endpoint allows the beta and `G2CJourneyEnabled` is on.
    public static func internalBeta(endpoint: MessageEndpoint, owner: Owner, isCurrent: @escaping @MainActor () -> Bool,
                                    bearer: @escaping @MainActor () -> String?) -> LioJourneyClient? {
        guard endpoint.allowsDemoBetaActivation, LioJourneyFeature.enabledInBuild else { return nil }
        return LioJourneyClient(baseURL: endpoint.url, owner: owner, isCurrent: isCurrent, bearer: bearer) { request in
            let policy = URLSessionConfiguration.ephemeral
            policy.timeoutIntervalForResource = 30
            policy.urlCache = nil
            policy.httpCookieStorage = nil
            policy.urlCredentialStorage = nil
            let delegate = LioRelayNoRedirect(bodyLength: request.httpBody?.count ?? 0, uploadFinished: nil)
            let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (stream, response) = try await session.bytes(for: request)
            let limit = min(endpoint.maximumResponseBytes, Self.maximumResponseBytes)
            guard response.expectedContentLength <= limit else { throw LioJourneyFailure.unavailable }
            var body = Data()
            for try await byte in stream {
                guard body.count < limit else { throw LioJourneyFailure.unavailable }
                body.append(byte)
            }
            return (body, response)
        }
    }
}
#endif
