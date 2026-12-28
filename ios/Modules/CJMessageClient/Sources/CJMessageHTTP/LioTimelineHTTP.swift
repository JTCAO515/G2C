import CJMessageClient
import Foundation
import HTTPTypes
import Network
import OpenAPIRuntime

/// Uses the signed Beta endpoint and the existing account-bound credential provider.
@MainActor
public final class LioTimelineHTTP {
    public enum Acceptance: Sendable {
        case accepted(conversationID: String)
        case notSent, dailyLimit, rejected
        /// 503 "busy" (`X-G2C-Busy`): the server turned the request away before it did anything. The same message ID may be
        /// sent again as it was; it is never a failed send and never the daily limit (which is 429 / `quota`).
        case busy(LioBusyAdvice)
    }

    public struct SavedChat: Sendable, Equatable {
        public let id: String
        public let title: String
    }

    private let scope: StorageScope
    private let lease: Lease
    private let credentials: any MessageCredentialsProvider
    private let transport: NoRedirectTransport
    private let connectivity: LioConnectivity?
    private let firstChatRecovery: MessageRecovery?
    private var firstChatInFlight = false
    // Includes the credential wait before submitFirst can stage its journal entry.
    private var preparingFirstSends = 0
    /// First messages the server turned away as busy in this process: the only ones that may be sent again without a lookup.
    private var busyTurnedAway: Set<Data> = []
    private var defaultCalendarConversationID: String?
    /// The reminder kinds the traveler has turned off, read at each send (#2852). Unset, a send carries no header.
    public var mutedReminderKinds: (@MainActor () -> [String])?
    private var richDeclaration = LioAnswerRichDeclaration()
    private var showDeclaration = LioAnswerRichDeclaration()
    private var answerBlockV2Declaration = LioAnswerRichDeclaration()

    /// Request kinds named only for on-device problem notes.
    public enum RequestKind: Sendable, Equatable, CaseIterable {
        case send, firstLookup, timeline, exploration, tripHistory, undo, memoryChoice, sessionCheck
    }

    /// The latest attempted request of this client. It never decides an outcome:
    /// thrown errors, fences and retries are unchanged. `httpStatus` is nil when
    /// no response arrived (or the attempt stopped before the transport).
    /// `serverReference` is the response's `X-Request-ID` when it is a UUID; it is not a
    /// secret and lets a reported failure be matched with the service's own request log.
    public struct Observation: Sendable, Equatable {
        public let kind: RequestKind
        public let httpStatus: Int?
        public let offline: Bool
        public let serverReference: String?

        public init(kind: RequestKind, response: HTTPResponse, offline: Bool) {
            let traces = response.headerFields.filter { $0.name.canonicalName == "x-request-id" }
            let reference = traces.count == 1 ? traces.first.flatMap { UUID(uuidString: $0.value)?.uuidString } : nil
            self.init(kind: kind, httpStatus: response.status.code, offline: offline, serverReference: reference)
        }

        public init(kind: RequestKind, httpStatus: Int?, offline: Bool, serverReference: String? = nil) {
            self.kind = kind
            self.httpStatus = httpStatus
            self.offline = offline
            self.serverReference = serverReference
        }
    }
    public private(set) var lastObservation: Observation?

    @TaskLocal private static var observationSink: (@MainActor @Sendable (Observation) -> Void)?

    /// A diagnostic scope follows this async operation, including actor hops.
    /// Concurrent operations never share its response metadata or gain authority.
    public static func observing<Value: Sendable>(
        _ sink: @escaping @MainActor @Sendable (Observation) -> Void,
        operation: @Sendable () async throws -> Value
    ) async rethrows -> Value {
        try await $observationSink.withValue(sink, operation: operation)
    }

    private func observe(_ kind: RequestKind, _ response: HTTPResponse? = nil) {
        let observation = response.map { Observation(kind: kind, response: $0, offline: connectivity?.offline == true) }
            ?? Observation(kind: kind, httpStatus: nil, offline: connectivity?.offline == true)
        lastObservation = observation
        Self.observationSink?(observation)
    }

    func observedDefaultCalendarConversationID() throws -> String {
        guard let id = defaultCalendarConversationID else { throw MessageHTTPFailure.exchangeUnknown }
        return id
    }

    private func bindDefaultCalendarConversation(_ id: String) throws {
        guard defaultCalendarConversationID == nil || defaultCalendarConversationID == id else {
            throw MessageHTTPFailure.invalidResponse
        }
        defaultCalendarConversationID = id
    }

    public convenience init(endpoint: MessageEndpoint, scope: StorageScope, lease: Lease,
                            credentials: any MessageCredentialsProvider,
                            firstChatRecovery: MessageRecovery? = nil,
                            validate: @escaping @MainActor @Sendable () throws -> Void) throws {
        let transport = try NoRedirectTransport.lioTimeline(endpoint: endpoint, validate: validate)
        self.init(scope: scope, lease: lease, credentials: credentials, transport: transport,
                  monitorNetwork: true, firstChatRecovery: firstChatRecovery)
    }

    init(scope: StorageScope, lease: Lease, credentials: any MessageCredentialsProvider,
         transport: NoRedirectTransport, monitorNetwork: Bool = false,
         firstChatRecovery: MessageRecovery? = nil) {
        self.scope = scope
        self.lease = lease
        self.credentials = credentials
        self.transport = transport
        self.firstChatRecovery = firstChatRecovery
        connectivity = monitorNetwork ? LioConnectivity() : nil
    }

    public func submit(_ original: LioTimelineWire.Send) async throws -> Acceptance {
        if original.startsNewChat, firstChatRecovery == nil {
            throw MessageHTTPFailure.productionActivationUnavailable
        }
        if original.startsNewChat { preparingFirstSends += 1 }
        defer { if original.startsNewChat { preparingFirstSends -= 1 } }
        observe(.send)
        let token = try await bearer()
        if connectivity?.offline == true { return .notSent }
        if original.startsNewChat, let firstChatRecovery {
            return try await submitFirst(original, bearer: token, recovery: firstChatRecovery)
        }
        return try await exchange(original, bearer: token).acceptance
    }

    /// The first accepted original and its verified receipt are stored by
    /// account in the existing encrypted action journal.
    public func savedChats() throws -> [SavedChat] {
        try savedChats(requiringSettledFirstSends: false)
    }

    /// A read-only check for leaving a legacy blank. The position may predate a journal write.
    /// Never reconcile a missing receipt or change what read-only history can display.
    public func savedChats(requiringSettledFirstSends: Bool) throws -> [SavedChat] {
        guard let firstChatRecovery else { throw MessageHTTPFailure.productionActivationUnavailable }
        let records = try recordedFirstActions(in: firstChatRecovery)
        if requiringSettledFirstSends {
            guard preparingFirstSends == 0, !firstChatInFlight, records.allSatisfy({
                $0.record.phase == .accepted || $0.record.phase == .notAccepted
            }) else { throw RecoveryError.queryOnly }
        }
        let chats = try records.compactMap { entry -> SavedChat? in
            guard entry.record.phase == .accepted else { return nil }
            guard let receipt = entry.record.receipt else { throw RecoveryError.receiptMismatch }
            return SavedChat(id: try entry.original.confirm(receipt), title: entry.title)
        }
        guard Set(chats.map { Data($0.id.utf8) }).count == chats.count else {
            throw RecoveryError.invalidSnapshot
        }
        return chats.sorted { $0.id.utf8.lexicographicallyPrecedes($1.id.utf8) }
    }

    /// Only absence of an original action or a recorded rejection proves that
    /// a first question can return to a blank composer. An interrupted staged
    /// action remains query-only under MessageRecovery's existing policy.
    public func firstChatCanReturnToDraft(messageID: String) throws -> Bool {
        guard let firstChatRecovery else { throw MessageHTTPFailure.productionActivationUnavailable }
        guard let record = try firstChatRecovery.action(messageID: messageID, lease: lease) else { return true }
        guard try LioTimelineWire.Send.recordedFirst(record.originalUTF8, messageID: record.messageID) != nil else {
            throw RecoveryError.invalidSnapshot
        }
        return record.phase == .notAccepted
    }

    /// Only a signed lookup of the recorded ID and exact digest may resolve a lost first receipt.
    public func reconcileFirstChat(messageID: String? = nil) async throws -> String? {
        observe(.firstLookup)
        guard let firstChatRecovery else { throw MessageHTTPFailure.productionActivationUnavailable }
        guard !firstChatInFlight else { return nil }
        let records = try recordedFirstActions(in: firstChatRecovery)
        if let messageID, let entry = records.first(where: { $0.record.messageID.utf8.elementsEqual(messageID.utf8) }),
           entry.record.phase == .accepted {
            guard let receipt = entry.record.receipt else { throw RecoveryError.receiptMismatch }
            return try entry.original.confirm(receipt)
        }
        let pending = records.filter { $0.record.phase == .queryRequired || $0.record.phase == .notObserved }
        guard pending.count <= 1 else { throw RecoveryError.invalidSnapshot }
        guard let entry = pending.first,
              messageID.map({ entry.record.messageID.utf8.elementsEqual($0.utf8) }) ?? true else { return nil }
        firstChatInFlight = true
        defer { firstChatInFlight = false }
        let token = try await bearer()
        let operation = try firstChatRecovery.beginQuery(messageID: entry.record.messageID, lease: lease)
        let result: FirstChatLookup
        do {
            result = try await readFirstChat(entry.original, inputSHA256: entry.record.inputSHA256, bearer: token)
            try Task.checkCancellation()
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            try firstChatRecovery.observeUnknown(operation)
            throw error
        }
        switch result {
        case .missing:
            try firstChatRecovery.observeNotObserved(operation)
            return nil
        case .conflict:
            try firstChatRecovery.observeIntegrityError(operation)
            return nil
        case .confirmed(let id, let receipt):
            try firstChatRecovery.observeReceipt(operation, messageID: entry.record.messageID,
                                                inputSHA256: entry.record.inputSHA256, receipt: receipt)
            return id
        }
    }

    private enum FirstChatLookup { case missing, conflict, confirmed(String, Data) }

    private func readFirstChat(_ original: LioTimelineWire.Send, inputSHA256: String,
                               bearer: String) async throws -> FirstChatLookup {
        let (response, body) = try await transport.readLioFirstReceipt(original, inputSHA256: inputSHA256, bearer: bearer,
            observedResponse: { [self] response in if !Task.isCancelled { observe(.firstLookup, response) } })
        observe(.firstLookup, response)
        let bytes = try await json(response, body, limit: 65_536)
        switch response.status.code {
        case 200:
            guard let result = try await Self.decodeOffMainActor({ try original.confirmLookup(bytes) }) else { return .missing }
            return .confirmed(result.id, result.receipt)
        case 409:
            let failure = try await Self.decodeOffMainActor {
                try validateUnambiguousJSON(bytes)
                return try JSONDecoder().decode(Failure.self, from: bytes).failure
            }
            guard failure == "unavailable" else {
                throw MessageHTTPFailure.invalidResponse
            }
            return .conflict
        default:
            throw MessageHTTPFailure.exchangeUnknown
        }
    }

    private func submitFirst(_ original: LioTimelineWire.Send, bearer token: String,
                             recovery: MessageRecovery) async throws -> Acceptance {
        guard !firstChatInFlight else { throw RecoveryError.queryOnly }
        let previous = try recordedFirstActions(in: recovery)
        let key = Data(original.messageID.utf8)
        let turnedAway = busyTurnedAway.contains(key)
        guard !previous.contains(where: {
            $0.record.phase != .accepted && $0.record.phase != .notAccepted
                && !(turnedAway && $0.record.phase == .queryRequired && Data($0.record.messageID.utf8) == key)
        }) else {
            throw RecoveryError.queryOnly
        }
        firstChatInFlight = true
        defer { firstChatInFlight = false }
        try recovery.stage(messageID: original.messageID, originalUTF8: original.originalUTF8, lease: lease)
        if turnedAway {
            // A busy rejection never reached the application: the exact original goes out again under its own ID.
            busyTurnedAway.remove(key)
            try recovery.authorizeOriginalResubmission(messageID: original.messageID, lease: lease)
        }
        let submission = try recovery.beginSubmission(messageID: original.messageID, lease: lease)
        let outcome: SendOutcome
        do {
            outcome = try await exchange(original, bearer: token)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            try recovery.observeUnknown(submission.operation)
            throw error
        }
        switch outcome {
        case .accepted(_, let receipt):
            guard let record = try recovery.action(messageID: original.messageID, lease: lease) else {
                throw RecoveryError.receiptMismatch
            }
            try recovery.observeReceipt(submission.operation, messageID: original.messageID,
                                        inputSHA256: record.inputSHA256, receipt: receipt)
        case .rejected(let status, let proof):
            try recovery.observeSubmissionRejection(submission.operation, httpStatus: status, responseUTF8: proof)
        case .busy:
            // Nothing was done on the server. The record stays "query required" (so a restart looks it up, as for any
            // send without an answer); this process may send the same original again at once.
            try recovery.observeUnknown(submission.operation)
            busyTurnedAway.insert(key)
        }
        return outcome.acceptance
    }

    private func recordedFirstActions(in recovery: MessageRecovery) throws -> [(record: ActionRecord, original: LioTimelineWire.Send, title: String)] {
        let projection = try recovery.localProjection(scope: scope, lease: lease)
        return try projection.actions.compactMap { item in
            guard let record = try recovery.action(messageID: item.messageID, lease: lease) else {
                throw RecoveryError.invalidSnapshot
            }
            guard let parsed = try LioTimelineWire.Send.recordedFirst(record.originalUTF8, messageID: record.messageID) else {
                return nil
            }
            return (record, parsed.original, parsed.title)
        }
    }

    private enum SendOutcome {
        case accepted(String, Data)
        case rejected(Int, Data)
        case busy(LioBusyAdvice)

        var acceptance: Acceptance {
            switch self {
            case .accepted(let id, _): .accepted(conversationID: id)
            case .rejected(let status, _): status == 429 ? .dailyLimit : .rejected
            case .busy(let advice): .busy(advice)
            }
        }
    }

    private func exchange(_ original: LioTimelineWire.Send, bearer token: String) async throws -> SendOutcome {
        let (response, body) = try await transport.sendLio(original, bearer: token, mutedReminderKinds: mutedReminderKinds?() ?? [], observedResponse: { [self] response in
            if !Task.isCancelled { observe(.send, response) }
        })
        observe(.send, response)
        let status = response.status.code
        if status == 503, let marked = LioBusyAdvice.scope(of: response) {
            // The header is enough; the body (when it is JSON) only has to agree and is otherwise ignored.
            return .busy(LioBusyAdvice(response: response, scope: marked))
        }
        let bytes = try await json(response, body, limit: 65_536)
        if status == 503, LioBusyAdvice.bodyIsBusy(bytes) {
            return .busy(LioBusyAdvice(response: response, scope: .server))
        }
        // The v2 route uses 400 for invalid input before acceptance. Access
        // failures can also come from reconciling an earlier uncertain commit.
        if status == 429 || (status == 400 && original.startsNewChat) {
            let expected = status == 429 ? "quota" : "unavailable"
            try await Self.decodeOffMainActor {
                if original.version == .v4 {
                    try LioNative4Envelope.rejection(bytes, expected: expected)
                } else {
                    try validateUnambiguousJSON(bytes)
                    guard try JSONDecoder().decode(Failure.self, from: bytes).failure == expected else {
                        throw MessageHTTPFailure.invalidResponse
                    }
                }
            }
            return .rejected(status, bytes)
        }
        guard status == 200 else { throw MessageHTTPFailure.exchangeUnknown }
        let id = try await Self.decodeOffMainActor { try original.confirm(bytes) }
        if original.version == .v3, original.conversationID == nil, !original.startsNewChat {
            try bindDefaultCalendarConversation(id)
        }
        return .accepted(id, bytes)
    }

    /// `declaresAnswerLayout` adds `accepts=LIO-answer-followups.1` to a v2 read (#1727); without it the request is
    /// exactly what it was before. `declaresAnswerRich` asks for `LIO-answer-rich.1` instead (#1991). A server that
    /// does not know it answers 400: the same page is then read once more with followups.1, and rich is not tried
    /// again for 15 minutes (kept in memory only, so a restart tries it at once).
    public func timeline(conversationID: String? = nil, before: String? = nil,
                         version: LioTimelineWire.Version = .v1,
                         declaresAnswerLayout: Bool = false,
                         declaresAnswerRich: Bool = false,
                         declaresAnswerShow: Bool = false,
                         declaresAnswerBlockV2: Bool = false) async throws -> LioTimelineWire.Page {
        observe(.timeline)
        let token = try await bearer()
        let observed: @MainActor @Sendable (HTTPResponse) -> Void = { [self] response in
            if !Task.isCancelled { observe(.timeline, response) }
        }
        // Rich includes followups.1, so a build that asks for rich at least declares that.
        let layout = declaresAnswerLayout || declaresAnswerRich
        var rich = declaresAnswerRich && version == .v2 && richDeclaration.allows(at: Date())
        // rich.2 is rich.1 plus cards (#2836): a server that does not know it gets the same page asked with rich.1.
        var show = rich && declaresAnswerShow && showDeclaration.allows(at: Date())
        // Build 109 WS-3: AnswerBlock.v2 negotiates cleanly on v2 timeline and degrades smoothly on 400.
        let answerBlockV2 = declaresAnswerBlockV2 && version == .v2 && answerBlockV2Declaration.allows(at: Date())
        var (response, body) = try await transport.readLio(conversationID: conversationID, before: before, bearer: token,
            version: version, declaresAnswerLayout: layout, declaresAnswerRich: rich, declaresAnswerShow: show,
            declaresAnswerBlockV2: answerBlockV2, observedResponse: observed)
        observe(.timeline, response)
        if answerBlockV2, response.status.code == 400 {
            answerBlockV2Declaration.refused(at: Date())
            (response, body) = try await transport.readLio(conversationID: conversationID, before: before, bearer: token,
                version: version, declaresAnswerLayout: layout, declaresAnswerRich: rich, declaresAnswerShow: show,
                declaresAnswerBlockV2: false, observedResponse: observed)
            observe(.timeline, response)
        }
        if show, response.status.code == 400 {
            showDeclaration.refused(at: Date())
            show = false
            (response, body) = try await transport.readLio(conversationID: conversationID, before: before, bearer: token,
                version: version, declaresAnswerLayout: layout, declaresAnswerRich: true, declaresAnswerShow: false,
                declaresAnswerBlockV2: false, observedResponse: observed)
            observe(.timeline, response)
        }
        if rich, response.status.code == 400 {
            richDeclaration.refused(at: Date())
            rich = false
            (response, body) = try await transport.readLio(conversationID: conversationID, before: before, bearer: token,
                version: version, declaresAnswerLayout: layout, declaresAnswerRich: false, declaresAnswerShow: false,
                declaresAnswerBlockV2: false, observedResponse: observed)
            observe(.timeline, response)
        }
        guard response.status.code == 200 else { throw MessageHTTPFailure.invalidResponse }
        let bytes = try await json(response, body, limit: 4_500_000)
        let page = try await Self.decodeOffMainActor {
            try LioTimelineWire.decodePage(bytes, for: conversationID, version: version)
        }
        if version == .v3, conversationID == nil, let id = page.conversationID {
            try bindDefaultCalendarConversation(id)
        }
        if let before, page.messages.contains(where: { $0.id.utf8.elementsEqual(before.utf8) }) {
            throw MessageHTTPFailure.invalidResponse
        }
        return page
    }

    /// LIO-timeline-status.1: one cheap read that says whether the full timeline changed. Same bearer and session checks
    /// as `timeline`. Nothing is recorded in `lastObservation` and nothing is logged: a probe never stands in for the
    /// request a person's problem note is about. 404 and 429 are told apart (`LioTimelineStatusFailure`), as is a
    /// lost sign-in; any other answer that is not the contract's 200 is `invalidResponse`.
    public func timelineStatus(conversationID: String? = nil) async throws -> LioTimelineStatusWire.Status {
        let token = try await bearer()
        let (response, body) = try await transport.readLioTimelineStatus(conversationID: conversationID, bearer: token)
        switch response.status.code {
        case 200:
            let bytes = try await json(response, body, limit: LioTimelineStatusWire.maximumBytes)
            return try await Self.decodeOffMainActor {
                try LioTimelineStatusWire.decode(bytes, for: conversationID)
            }
        case 404: throw LioTimelineStatusFailure.unavailable
        case 429: throw LioTimelineStatusFailure.rateLimited
        case 401, 403: throw LioTimelineStatusFailure.sessionInvalid
        default: throw MessageHTTPFailure.invalidResponse
        }
    }

    /// Explicit native4 read, preserving its typed presentation instead of using the legacy page decoder.
    public func exploration(conversationID: String? = nil, before: String? = nil) async throws -> LioExplorationWire.Page {
        observe(.exploration)
        let token = try await bearer()
        let (response, body) = try await transport.readLio(conversationID: conversationID, before: before,
                                                         bearer: token, version: .v4,
                                                         observedResponse: { [self] response in if !Task.isCancelled { observe(.exploration, response) } })
        observe(.exploration, response)
        guard response.status.code == 200 else { throw MessageHTTPFailure.invalidResponse }
        let bytes = try await json(response, body, limit: 4_500_000)
        let page = try await Self.decodeOffMainActor {
            try LioExplorationWire.decodePage(bytes, for: conversationID)
        }
        if let before, page.messages.contains(where: { $0.id.utf8.elementsEqual(before.utf8) }) {
            throw MessageHTTPFailure.invalidResponse
        }
        return page
    }

    func tripHistory(before: String?, conversationID: String? = nil,
                      version: LioTimelineWire.Version? = nil) async throws -> LioTripHistoryWire.Page {
        guard version != .v4 else { throw MessageHTTPFailure.invalidConfiguration }
        let bytes = try await historyBytes(before: before, conversationID: conversationID, version: version)
        return try await Self.decodeOffMainActor {
            try LioTripHistoryWire.decodePage(bytes, before: before, conversationID: conversationID, version: version)
        }
    }

    /// Explicit v4 read. The original account lease must still own the response after all awaits
    /// and observation callbacks. No default conversation or legacy undo capability is inferred.
    public func readTripHistoryV4(conversationID: String, before: String? = nil,
                                  recovery: MessageRecovery) async throws -> LioTripHistoryWire.SnapshotPage {
        try recovery.validateScope(scope, lease: lease)
        let bytes = try await historyBytes(before: before, conversationID: conversationID, version: .v4)
        try recovery.validateScope(scope, lease: lease)
        let page = try await Self.decodeOffMainActor {
            try LioTripHistoryWire.decodeV4(bytes, before: before, conversationID: conversationID)
        }
        try recovery.validateScope(scope, lease: lease)
        return page
    }

    private func historyBytes(before: String?, conversationID: String?, version: LioTimelineWire.Version?) async throws -> Data {
        observe(.tripHistory)
        let token = try await bearer()
        let (response, body) = try await transport.readLioTrip(before: before, bearer: token,
                                                            conversationID: conversationID, version: version)
        observe(.tripHistory, response)
        guard response.status.code == 200 else { throw MessageHTTPFailure.invalidResponse }
        return try await json(response, body, limit: 4_500_000)
    }

    /// #1723 PR-2: one structured trip read, returned as received for the caller to check against its card.
    /// Only the trip id is sent. A 200 body is kept up to `tripStructuredMaximumBytes` and any other status's
    /// body up to 64 KB; a longer body throws. Nothing here is logged.
    public struct TripStructuredResponse: Sendable, Equatable {
        public let status: Int
        /// The response's single `X-Request-ID`, which a read.3 body must repeat; nil when absent or repeated.
        public let requestID: String?
        public let bytes: Data

        public init(status: Int, requestID: String?, bytes: Data) {
            self.status = status
            self.requestID = requestID
            self.bytes = bytes
        }
    }
    public static let tripStructuredMaximumBytes = 1_000_000

    public func readTripStructured(tripID: String) async throws -> TripStructuredResponse {
        let token = try await bearer()
        let (response, body) = try await transport.readTripStructured(tripID: tripID, bearer: token)
        let status = response.status.code
        let bytes = try await json(response, body, limit: status == 200 ? Self.tripStructuredMaximumBytes : 65_536)
        let traces = response.headerFields.filter { $0.name.canonicalName == "x-request-id" }
        return TripStructuredResponse(status: status, requestID: traces.count == 1 ? traces.first?.value : nil, bytes: bytes)
    }

    func submitUndo(_ undo: LioTripHistoryWire.Undo) async throws -> LioTripHistoryClient.SubmissionResult {
        observe(.undo)
        let token = try await bearer()
        let (response, body) = try await transport.sendLioUndo(undo, bearer: token)
        observe(.undo, response)
        let bytes = try await json(response, body, limit: 65_536)
        switch response.status.code {
        case 200:
            let committed = try await Self.decodeOffMainActor { try undo.committed(bytes) }
            guard committed else { throw MessageHTTPFailure.exchangeUnknown }
            return .committed(bytes)
        case 409:
            let failure = try await Self.decodeOffMainActor {
                try validateUnambiguousJSON(bytes)
                return try JSONDecoder().decode(Failure.self, from: bytes).failure
            }
            guard failure == "unavailable" else {
                throw MessageHTTPFailure.exchangeUnknown
            }
            return .conflict(bytes)
        default:
            throw MessageHTTPFailure.exchangeUnknown
        }
    }

    func readUndo(_ undo: LioTripHistoryWire.Undo) async throws -> Data? {
        observe(.undo)
        let token = try await bearer()
        let (response, body) = try await transport.readLioUndo(undo, bearer: token)
        observe(.undo, response)
        guard response.status.code == 200 else { throw MessageHTTPFailure.exchangeUnknown }
        let bytes = try await json(response, body, limit: 65_536)
        return try await Self.decodeOffMainActor { try undo.committed(bytes) } ? bytes : nil
    }

    /// The undo of an automatic save (#1994). Nothing is observed or logged here: the request and the answer hold ids
    /// and hashes only, and the caller decides what the traveller sees.
    func submitTripUndo(_ undo: LioTripUndoWire.Request) async throws -> LioTripUndoWire.Reply {
        let token = try await bearer()
        let (response, body) = try await transport.sendLioTripUndo(undo, bearer: token)
        return try await tripUndoReply(response, body, for: undo)
    }

    func readTripUndoReceipt(_ undo: LioTripUndoWire.Request) async throws -> LioTripUndoWire.Reply {
        let token = try await bearer()
        let (response, body) = try await transport.readLioTripUndoReceipt(undo, bearer: token)
        return try await tripUndoReply(response, body, for: undo)
    }

    /// 200 must be the contract's receipt for this action; 409 and 403 are the server's own refusals; everything else
    /// (including a 200 that is not the receipt) is an answer that is not known.
    private func tripUndoReply(_ response: HTTPResponse, _ body: HTTPBody?, for undo: LioTripUndoWire.Request) async throws -> LioTripUndoWire.Reply {
        switch response.status.code {
        case 200:
            guard let bytes = try? await json(response, body, limit: 65_536),
                  let committed = try? await Self.decodeOffMainActor({ try LioTripUndoWire.committed(bytes, for: undo) }) else { return .other }
            return committed ? .committed : .notCommitted
        case 409: return .changed
        case 403: return .refused
        default: return .other
        }
    }

    func submitMemoryChoice(_ action: LioMemoryWire.Action) async throws -> LioMemoryActionsClient.SubmissionResult {
        observe(.memoryChoice)
        let token = try await bearer()
        let (response, body) = try await transport.sendLioMemoryChoice(action, bearer: token)
        observe(.memoryChoice, response)
        let bytes = try await json(response, body, limit: 65_536)
        switch response.status.code {
        case 200: return .receipt(bytes)
        case 409:
            let failure = try await Self.decodeOffMainActor {
                try validateUnambiguousJSON(bytes)
                return try JSONDecoder().decode(Failure.self, from: bytes).failure
            }
            guard failure == "unavailable" else {
                throw MessageHTTPFailure.exchangeUnknown
            }
            return .conflict(bytes)
        default:
            throw MessageHTTPFailure.exchangeUnknown
        }
    }

    func readMemoryChoice(_ action: LioMemoryWire.Action) async throws -> Data {
        observe(.memoryChoice)
        let token = try await bearer()
        let (response, body) = try await transport.readLioMemoryChoice(action, bearer: token)
        observe(.memoryChoice, response)
        guard response.status.code == 200 else { throw MessageHTTPFailure.exchangeUnknown }
        return try await json(response, body, limit: 65_536)
    }

    /// The account's memory consent (#1999). 200 is a receipt; a refusal retrying cannot change is reported as such;
    /// everything else (503, no answer, a body that is not the contract's) throws, and the caller retries later.
    func submitMemoryConsent(_ request: LioMemoryConsentWire.Request) async throws -> LioMemoryConsentClient.Outcome {
        observe(.memoryChoice)
        let token = try await bearer()
        let (response, body) = try await transport.sendLioMemoryConsent(request, bearer: token)
        observe(.memoryChoice, response)
        return try await memoryConsentOutcome(response, body)
    }

    func readMemoryConsent() async throws -> LioMemoryConsentClient.Outcome {
        observe(.memoryChoice)
        let token = try await bearer()
        let (response, body) = try await transport.readLioMemoryConsent(bearer: token)
        observe(.memoryChoice, response)
        return try await memoryConsentOutcome(response, body)
    }

    /// The account's chat review consent (#2790), the same answers as the memory consent. Problem notes file it under the
    /// memory choice kind (a consent write of the same shape); that kind decides nothing.
    func submitChatReviewConsent(_ request: LioChatReviewConsentWire.Request) async throws -> LioChatReviewConsentClient.Outcome {
        observe(.memoryChoice)
        let token = try await bearer()
        let (response, body) = try await transport.sendLioChatReviewConsent(request, bearer: token)
        observe(.memoryChoice, response)
        return try await chatReviewConsentOutcome(response, body)
    }

    func readChatReviewConsent() async throws -> LioChatReviewConsentClient.Outcome {
        observe(.memoryChoice)
        let token = try await bearer()
        let (response, body) = try await transport.readLioChatReviewConsent(bearer: token)
        observe(.memoryChoice, response)
        return try await chatReviewConsentOutcome(response, body)
    }

    private func chatReviewConsentOutcome(_ response: HTTPResponse, _ body: HTTPBody?) async throws -> LioChatReviewConsentClient.Outcome {
        switch response.status.code {
        case 200:
            let bytes = try await json(response, body, limit: 65_536)
            return .accepted(try await Self.decodeOffMainActor { try LioChatReviewConsentWire.decodeReceipt(bytes) })
        case 400, 401, 403, 409:
            return .refused(status: response.status.code)
        default:
            throw MessageHTTPFailure.exchangeUnknown
        }
    }

    private func memoryConsentOutcome(_ response: HTTPResponse, _ body: HTTPBody?) async throws -> LioMemoryConsentClient.Outcome {
        switch response.status.code {
        case 200:
            let bytes = try await json(response, body, limit: 65_536)
            return .accepted(try await Self.decodeOffMainActor { try LioMemoryConsentWire.decodeReceipt(bytes) })
        case 400, 401, 403, 409:
            return .refused(status: response.status.code)
        default:
            throw MessageHTTPFailure.exchangeUnknown
        }
    }

    /// Runs strict JSON parsing and decoding off `@MainActor` while propagating parent task cancellation.
    nonisolated static func decodeOffMainActor<T: Sendable>(
        _ decode: @escaping @Sendable () throws -> T
    ) async throws -> T {
        try Task.checkCancellation()
        let task = Task.detached(priority: .userInitiated) {
            try Task.checkCancellation()
            return try decode()
        }
        return try await withTaskCancellationHandler {
            let result = try await task.value
            try Task.checkCancellation()
            return result
        } onCancel: {
            task.cancel()
        }
    }

    private func bearer() async throws -> String {
        guard let token = try await credentials.bearer(for: scope, lease: lease),
              !token.isEmpty, !token.contains(","), !token.contains(where: \.isWhitespace) else {
            throw MessageHTTPFailure.credentialsUnavailable
        }
        return token
    }

    private func json(_ response: HTTPResponse, _ body: HTTPBody?, limit: Int) async throws -> Data {
        guard response.headerFields[.contentType]?.split(separator: ";").first?.lowercased() == "application/json",
              let body else { throw MessageHTTPFailure.invalidResponse }
        let bytes = try await Data(collecting: body, upTo: limit)
        try Task.checkCancellation()
        return bytes
    }

    private struct Failure: Decodable { let failure: String }
}


/// A known absence of a network path before a POST permits an explicit resend.
/// Errors returned after invoking the transport remain uncertain.
@MainActor
private final class LioConnectivity {
    private let monitor = NWPathMonitor()
    private(set) var offline = false

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            let offline = path.status == .unsatisfied
            Task { @MainActor in self?.offline = offline }
        }
        monitor.start(queue: DispatchQueue(label: "g2c.lio.connectivity"))
    }

    deinit { monitor.cancel() }
}
