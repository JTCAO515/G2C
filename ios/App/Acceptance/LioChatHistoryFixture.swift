// Intercepted transport for the actual signed chat library in simulator acceptance.
#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
import CJMessageClient
@testable import CJMessageHTTP
import CryptoKit
import HTTPTypes
import OpenAPIRuntime

private struct LioChatHistoryFixture: View {
    let shell: ShellState
    @State private var clients: Result<ChatHistoryClients, any Error>?

    var body: some View {
        Group {
            switch clients {
            case .success(let clients):
                let arguments = ProcessInfo.processInfo.arguments
                let suspended = arguments.contains("--lio-support-suspended")
                let draftStorage: LocalSupportDraftStorage? = arguments.contains("--lio-support-draft-fence")
                    ? LocalSupportDraftStorage(load: { "Synthetic help draft" }, save: { _ in }, clear: {}) : nil
                LioHome(language: shell.language.lio, service: clients.original, isDemo: false,
                        chatLibrary: clients.library,
                        session: .init(revision: clients.id, available: !suspended, showsRetry: suspended),
                        showsTools: arguments.contains("--lio-support-sos"),
                        toolsDraftStorage: draftStorage, toolsSessionIsCurrent: { !suspended }) {
                    LioMenuSettings(shell: shell)
                    if arguments.contains("--lio-legacy-blank-acceptance") || arguments.contains("--lio-chat-recovery-acceptance")
                        || arguments.contains("--lio-chat-first-refusal-acceptance") {
                        ChatHistoryCounters(transport: clients.transport)
                    }
                    if arguments.contains("--lio-chat-recovery-acceptance") {
                        Button("Recreate client") { self.clients = Result { try clients.recreated(shell: shell) } }
                            .accessibilityIdentifier("synthetic.chat.recreate")
                    }
                }
                .id(clients.id)
            case .failure(let error):
                Text("Synthetic chat setup failed: \(String(reflecting: error))")
            case nil:
                ProgressView()
            }
        }
        .task {
            guard clients == nil else { return }
            do {
                clients = .success(try await ChatHistoryClients.prepared(shell: shell))
            } catch {
                clients = .failure(error)
            }
        }
    }
}

@MainActor
private struct ChatHistoryClients {
    let id = UUID()
    let original: LioService
    let library: LioChatLibrary
    private let source: ChatHistorySource
    private let lease: Lease

    var transport: ChatHistoryTransport { source.scenario }

    static func prepared(shell: ShellState) async throws -> Self {
        let arguments = ProcessInfo.processInfo.arguments
        let position = LioChatContinuity()
        let source = try ChatHistorySource(shell: shell)
        let seeded = try Self(shell: shell, source: source, continuity: position)
        let language = shell.language.lio
        if arguments.contains("--lio-chat-before-stage-acceptance") {
            let blank = seeded.library.newChat()
            position.selectedID = blank.id
            position.firstQuestions[blank.id] = LioQuestion(messageID: UUID().uuidString,
                text: shell.language.text("A question before staging", "还没发出的合成问题"), language: language)
        } else if arguments.contains("--lio-chat-selected-lookup-failure-acceptance") {
            let blank = seeded.library.newChat()
            let original = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "Uncertain first question",
                locale: shell.language == .chinese ? .chinese : .english, destination: .newChat)
            position.selectedID = blank.id
            position.firstQuestions[blank.id] = LioQuestion(messageID: original.messageID,
                                                            text: "Uncertain first question", language: language)
            do {
                _ = try await source.client(lease: seeded.lease).submit(original)
                throw MessageHTTPFailure.invalidConfiguration
            } catch let error as URLError where error.code == .networkConnectionLost {}
        } else if arguments.contains("--lio-archive-acceptance") || arguments.contains("--lio-legacy-blank-acceptance")
                    || arguments.contains("--lio-chat-recovery-acceptance") {
            let past = try await seeded.seedPastChat(language: language)
            if arguments.contains("--lio-legacy-blank-acceptance") {
                let blank = seeded.library.newChat()
                position.selectedID = blank.id
                position.updateDraft("Legacy unsent draft", for: blank.id)
            } else if arguments.contains("--lio-chat-recovery-acceptance") {
                position.selectedID = past
            }
        }
        // Open the Home from the serialized legacy position, with the same
        // account journal that contains the intercepted acceptance receipt.
        let cold = LioChatContinuity()
        try cold.restorePosition(position.encodedPosition())
        return try Self(shell: shell, source: source, continuity: cold)
    }

    private init(shell: ShellState, source: ChatHistorySource, continuity: LioChatContinuity) throws {
        self.source = source
        let recovery = source.recovery, scope = source.scope
        let lease = try recovery.activate(scope)
        self.lease = lease
        let client = source.client(lease: lease)
        let original: LioService
        if ProcessInfo.processInfo.arguments.contains("--lio-chat-first-refusal-acceptance") {
            // Inject the definitive local input refusal explicitly. The
            // next user input still goes through the signed-chat fixture.
            let scenario = source.scenario
            original = LioService.timeline(send: { input in
                if await scenario.refuseOnce(input.messageID) { return .rejected }
                switch try await client.submit(input) {
                case .accepted(let id): return .accepted(conversationID: id)
                default: throw MessageHTTPFailure.invalidResponse
                }
            }, read: { id, before in
                try await client.timeline(conversationID: id, before: before)
            })
        } else {
            original = .signedTimeline(client)
        }
        self.original = original
        library = .signed(client: client, defaultService: original, language: { shell.language.lio }, continuity: continuity) { id in
            LioTripHistoryClient(timeline: client, recovery: recovery, scope: scope, lease: lease, conversationID: id)
        }
    }

    // Stage one accepted past chat through the intercepted transport. Keep
    // the original chat selected so opening the archive can prove isolation.
    func seedPastChat(language: LioLanguage) async throws -> Data {
        let past = library.newChat()
        let conversation = LioConversation(service: past.service)
        guard conversation.send("A past question", language: language),
              let pending = conversation.pending else { throw MessageHTTPFailure.invalidConfiguration }
        await conversation.receive(pending)
        guard conversation.turns.last?.answer == "A separate reply." else {
            throw MessageHTTPFailure.invalidConfiguration
        }
        return past.id
    }

    func recreated(shell: ShellState) throws -> Self {
        if ProcessInfo.processInfo.arguments.contains("--lio-chat-unrelated-recovery-acceptance") {
            let original = try LioTimelineWire.Send(messageID: "unrelated-first-pending", text: "Synthetic pending chat",
                                                    locale: .english, destination: .newChat)
            try source.recovery.stage(messageID: original.messageID, originalUTF8: original.originalUTF8, lease: lease)
            let attempt = try source.recovery.beginSubmission(messageID: original.messageID, lease: lease)
            try source.recovery.observeUnknown(attempt.operation)
        }
        let continuity = LioChatContinuity()
        if let previous = library.continuity { continuity.inherit(previous) }
        return try Self(shell: shell, source: source, continuity: continuity)
    }
}

private struct ChatHistoryCounters: View {
    let transport: ChatHistoryTransport
    @State private var posts: Int?

    var body: some View {
        Text(posts.map(String.init) ?? "Loading")
            .accessibilityIdentifier("synthetic.chat.posts")
            .task {
                let start = await transport.posts
                posts = start
            }
    }
}

@MainActor private struct ChatHistorySource {
    let scope: StorageScope
    let recovery: MessageRecovery
    private let transport: NoRedirectTransport
    let scenario: ChatHistoryTransport

    init(shell: ShellState, account: String? = nil) throws {
        let scope = try StorageScope(environment: "synthetic", account: account ?? UUID().uuidString)
        let recovery = MessageRecovery(storage: JourneyStorage())
        let endpoint = try MessageEndpoint(url: URL(string: "https://synthetic.invalid")!,
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 65_536)
        let locale: LioTimelineWire.Locale = shell.language == .chinese ? .chinese : .english
        let lookupFails = ProcessInfo.processInfo.arguments.contains("--lio-chat-selected-lookup-failure-acceptance")
        let scenario = ChatHistoryTransport(locale: locale, lookupFails: lookupFails)
        let transport = try NoRedirectTransport(interceptedTransport: scenario, messageEndpoint: endpoint,
                                                validateMessage: {}, lio: true)
        self.scope = scope; self.recovery = recovery; self.transport = transport; self.scenario = scenario
    }

    func client(lease: Lease) -> LioTimelineHTTP {
        LioTimelineHTTP(scope: scope, lease: lease, credentials: JourneyCredentials(),
                        transport: transport, firstChatRecovery: recovery)
    }
}

private actor ChatHistoryTransport: ClientTransport {
    private let originalID = "lio-dialogue-0123456789abcdef0123456789abcdef"
    private let newID = "lio-dialogue-abcdef0123456789abcdef0123456789"
    private let locale: LioTimelineWire.Locale
    private let lookupFails: Bool
    private var refusedMessageID: String?
    private var first: (id: String, text: String, digest: String)?
    private var receiptRead = false
    private var followUp: (id: String, text: String)?

    private(set) var posts = 0
    private var existingFollowUp: (id: String, text: String)?

    init(locale: LioTimelineWire.Locale, lookupFails: Bool) {
        self.locale = locale
        self.lookupFails = lookupFails
    }

    func refuseOnce(_ id: String) -> Bool {
        guard refusedMessageID == nil else { return false }
        refusedMessageID = id
        return true
    }

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        guard request.headerFields[.authorization] == "Bearer SYNTHETIC",
              let path = request.path, let route = URLComponents(string: path) else {
            throw MessageHTTPFailure.invalidConfiguration
        }
        let query = route.queryItems ?? []
        func value(_ name: String) -> String? { query.first { $0.name == name }?.value }
        if request.method == .post { posts += 1 }
        switch (request.method, route.path) {
        case (.get, "/v1/lio/timeline") where value("conversation_id").map({ $0 == originalID }) ?? true:
            var messages = [message(id: "sample-old", text: "An earlier question", answer: "An earlier reply.")]
            if let followUp {
                messages.append(message(id: followUp.id, text: followUp.text, answer: "An answer in the same chat."))
            }
            return try response(["version": "LIO-timeline.1", "conversation_id": originalID,
                                 "next_before": NSNull(), "messages": messages])
        case (.post, "/v1/lio/messages"):
            guard followUp == nil, let body else { throw MessageHTTPFailure.invalidConfiguration }
            let bytes = try await Data(collecting: body, upTo: 16_384)
            guard let fields = try JSONSerialization.jsonObject(with: bytes) as? [String: Any],
                  fields["version"] as? String == "LIO-message.1",
                  fields["locale"] as? String == locale.rawValue,
                  (fields["conversation_id"] as? String).map({ $0 == originalID }) ?? true,
                  let id = fields["message_id"] as? String, let text = fields["text"] as? String else {
                throw MessageHTTPFailure.invalidConfiguration
            }
            followUp = (id, text)
            return try response(["version": "LIO-message-receipt.1", "message_id": id, "conversation_id": originalID])
        case (.post, "/v2/lio/messages"):
            guard let body else { throw MessageHTTPFailure.invalidConfiguration }
            let bytes = try await Data(collecting: body, upTo: 16_384)
            guard let fields = try JSONSerialization.jsonObject(with: bytes) as? [String: Any],
                  fields["version"] as? String == "LIO-message.2",
                  fields["locale"] as? String == locale.rawValue,
                  let id = fields["message_id"] as? String,
                  let question = fields["text"] as? String, id != refusedMessageID else {
                throw MessageHTTPFailure.invalidConfiguration
            }
            if fields["conversation_id"] as? String == newID {
                guard receiptRead, existingFollowUp == nil, fields["new_conversation"] == nil,
                      question == "A new deliberate question" else { throw MessageHTTPFailure.invalidConfiguration }
                existingFollowUp = (id, question)
                return try response(["version": "LIO-message-receipt.2", "message_id": id, "conversation_id": newID])
            }
            guard first == nil, fields["new_conversation"] as? Bool == true, fields["conversation_id"] == nil else {
                throw MessageHTTPFailure.invalidConfiguration
            }
            first = (id, question, SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined())
            throw URLError(.networkConnectionLost)
        case (.get, "/v2/lio/messages"):
            if value("message_id") == "unrelated-first-pending" {
                return try response(["failure": "unavailable"], status: .serviceUnavailable)
            }
            guard let first, value("message_id") == first.id, value("input_sha256") == first.digest else {
                throw MessageHTTPFailure.invalidConfiguration
            }
            // A synthetic outage of the selected chat's own lookup: its action and draft must stay.
            if lookupFails { return try response(["failure": "unavailable"], status: .serviceUnavailable) }
            receiptRead = true
            return try response(["version": "LIO-message-lookup.2", "receipt": [
                "version": "LIO-message-receipt.2", "message_id": first.id, "conversation_id": newID
            ]])
        case (.get, "/v2/lio/timeline") where value("conversation_id") == newID:
            guard receiptRead, let first else { throw MessageHTTPFailure.invalidConfiguration }
            var messages = [message(id: first.id, text: first.text, answer: "A separate reply.")]
            if let existingFollowUp {
                messages.append(message(id: existingFollowUp.id, text: existingFollowUp.text, answer: "A reply in the continued chat."))
            }
            return try response(["version": "LIO-timeline.2", "conversation_id": newID,
                                 "next_before": NSNull(), "messages": messages])
        case (.get, "/v2/lio/trip") where value("conversation_id") == newID:
            return try response(["version": "LIO-trip-history.2", "conversation_id": newID,
                                 "current": NSNull(), "history": [], "undo_target": NSNull(), "next_before": NSNull()])
        default:
            throw MessageHTTPFailure.invalidConfiguration
        }
    }

    private func message(id: String, text: String, answer: String) -> [String: Any] {
        ["message_id": id, "text": text, "answer": answer, "status": "completed", "sources": []]
    }

    private func response(_ value: [String: Any], status: HTTPResponse.Status = .ok) throws -> (HTTPResponse, HTTPBody?) {
        var reply = HTTPResponse(status: status)
        reply.headerFields[.contentType] = "application/json"
        return (reply, HTTPBody(try JSONSerialization.data(withJSONObject: value)))
    }
}
#endif
