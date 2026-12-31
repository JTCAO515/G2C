import Foundation

// MARK: - Harness v4 Whitelisted Call Lio Tools (Read-Only & Draft-Only)

/// Strict allowlist of deterministic Harness v4 tools callable during a Call Lio session (Spec §3.2).
/// Direct itinerary mutation tools are strictly forbidden: `propose_trip_draft` produces a pending card ONLY.
public enum LioCallLioAllowedTool: String, CaseIterable, Equatable, Hashable, Sendable {
    case searchKB4676 = "search_kb_4676"
    case lookupPlace125c = "lookup_place_125c"
    case lookupBookingRule49 = "lookup_booking_rule_49"
    case buildShowCard = "build_showcard"
    case proposeTripDraft = "propose_trip_draft"

    public static func validated(_ raw: String) -> LioCallLioAllowedTool? {
        LioCallLioAllowedTool(rawValue: raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased())
    }
}

// MARK: - Session Ticket & Transport Protocol

public struct LioCallLioSessionTicket: Equatable, Sendable {
    public static let defaultSubprotocol = "g2c.voice.v2"

    public let sessionID: String
    public let track: LioCallLioTrack
    public let providerRegion: String
    public let wsURL: URL?
    public let wsSubprotocol: String
    public let webrtcSignalingURL: URL?
    public let ephemeralToken: String
    public let remainingSeconds: Int
    public let provenance: LioVoiceAIGCProvenance

    public init(
        sessionID: String,
        track: LioCallLioTrack,
        providerRegion: String,
        wsURL: URL?,
        wsSubprotocol: String = defaultSubprotocol,
        webrtcSignalingURL: URL? = nil,
        ephemeralToken: String,
        remainingSeconds: Int,
        provenance: LioVoiceAIGCProvenance = LioVoiceAIGCProvenance()
    ) {
        self.sessionID = sessionID
        self.track = track
        self.providerRegion = providerRegion
        self.wsURL = wsURL
        self.wsSubprotocol = wsSubprotocol
        self.webrtcSignalingURL = webrtcSignalingURL
        self.ephemeralToken = ephemeralToken
        self.remainingSeconds = max(0, remainingSeconds)
        self.provenance = provenance
    }

    /// Fail-closed compliance verification:
    /// 1. Provider region must be on the ADR-0020 allowlist (`dashscope_sg`, `dashscope_cn`, `gemini_live`, `ios_on_device`).
    /// 2. WebSocket URLs MUST use `wss://` (plaintext `ws://` permitted ONLY for `127.0.0.1` local tests).
    /// 3. WebRTC signaling URLs MUST use `https://` or `wss://` (plaintext permitted ONLY for `127.0.0.1` local tests).
    /// 4. URLs MUST NEVER embed auth tickets/tokens in query parameters or userinfo.
    /// 5. AIGC GB45438 provenance metadata must be compliant.
    public var isCompliantAndSafe: Bool {
        guard LioVoiceLensFeature.isProviderAllowed(providerRegion),
              provenance.isCompliantGB45438 else {
            return false
        }
        if let wsURL {
            guard Self.isSecureTransportURL(wsURL, allowedSecureSchemes: ["wss"], allowedLoopbackSchemes: ["ws"]) else {
                return false
            }
        }
        if let webrtcSignalingURL {
            guard Self.isSecureTransportURL(
                webrtcSignalingURL,
                allowedSecureSchemes: ["https", "wss"],
                allowedLoopbackSchemes: ["http", "ws"]
            ) else {
                return false
            }
        }
        return true
    }

    public static func isSecureTransportURL(
        _ url: URL,
        allowedSecureSchemes: Set<String>,
        allowedLoopbackSchemes: Set<String>
    ) -> Bool {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              let scheme = components.scheme?.lowercased(),
              let host = components.host?.lowercased(),
              !host.isEmpty,
              components.user == nil,
              components.password == nil else {
            return false
        }
        guard hasZeroQueryCredentials(url) else { return false }
        if allowedSecureSchemes.contains(scheme) {
            return true
        }
        if allowedLoopbackSchemes.contains(scheme) && host == "127.0.0.1" {
            return true
        }
        return false
    }

    public static func hasZeroQueryCredentials(_ url: URL) -> Bool {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return false
        }
        let forbiddenKeys: Set<String> = ["ticket", "token", "access_token", "authorization", "api_key", "key"]
        for item in components.queryItems ?? [] {
            if forbiddenKeys.contains(item.name.lowercased()) {
                return false
            }
        }
        return true
    }

    /// Builds `Sec-WebSocket-Protocol` subprotocols (NEVER puts ticket in query string).
    public var subprotocolHeaders: [String] {
        guard !ephemeralToken.isEmpty else { return [wsSubprotocol] }
        return [wsSubprotocol, "ticket.\(ephemeralToken)"]
    }
}

public struct LioCallLioTicketRequest: Equatable, Sendable {
    public let language: LioLanguage
    public let pickupMode: LioCallLioPickupMode
    public let audioGuideContext: LioCallLioAudioGuideContext?

    public init(
        language: LioLanguage,
        pickupMode: LioCallLioPickupMode,
        audioGuideContext: LioCallLioAudioGuideContext? = nil
    ) {
        self.language = language
        self.pickupMode = pickupMode
        self.audioGuideContext = audioGuideContext
    }

    public func jsonBody() -> [String: Any] {
        var payload: [String: Any] = [
            "lang": language.wireCode,
            "vad_mode": pickupMode.rawValue,
            "client_protocol": "qwen-audio-4-live",
            "supports_webrtc": true,
            "raw_audio_persistence": false,
        ]
        if let ctx = audioGuideContext {
            payload["audio_guide"] = [
                "tour_id": ctx.tourID,
                "waypoint_id": ctx.waypointID,
                "place_id": ctx.placeID,
                "city": ctx.city.rawValue,
            ]
        }
        return payload
    }
}

public enum LioCallLioTransportEvent: Equatable, Sendable {
    case connected(track: LioCallLioTrack, sessionID: String)
    case caption(speakerIsUser: Bool, text: String, isFinal: Bool)
    case avatarStateChanged(LioCallLioAvatarState)
    case toolCallStarted(tool: LioCallLioAllowedTool)
    case toolCallCompleted(spokenSummary: String, cards: [LioCallLioVisualCard])
    case standbyEntered(halfRate: Bool)
    case standbyResumed
    case networkQualityChanged(isWeak: Bool)
    case reconnecting
    case reconnected
    case balanceUpdated(remainingSeconds: Int)
    case disconnected(reason: LioCallLioEndReason)
}

/// Outbound control frames exchanged over `/api-ws/v1/live` (or WebRTC DataChannel).
public enum LioCallLioControlSignal: Equatable, Sendable {
    case setPickupMode(LioCallLioPickupMode)
    case setMuted(Bool)
    case enterStandby(reason: String)
    case resumeFromStandby
    case bargeIn(clearQueueMs: Double)
    case confirmTripDraft(draftID: String)
    case discardTripDraft(draftID: String)
    case close(reason: LioCallLioEndReason)

    public func toJSONPayload() -> [String: Any] {
        switch self {
        case .setPickupMode(let mode):
            ["type": "session.config", "vad_mode": mode.rawValue]
        case .setMuted(let muted):
            ["type": "audio.mute", "muted": muted]
        case .enterStandby(let reason):
            ["type": "session.standby", "reason": reason]
        case .resumeFromStandby:
            ["type": "session.resume"]
        case .bargeIn(let ms):
            ["type": "playback.interrupted", "clear_queue_ms": min(max(ms, 0), 5000)]
        case .confirmTripDraft(let draftID):
            ["type": "trip_draft.confirm", "draft_id": draftID]
        case .discardTripDraft(let draftID):
            ["type": "trip_draft.discard", "draft_id": draftID]
        case .close(let reason):
            ["type": "session.close", "reason": reason.rawValue]
        }
    }
}

public protocol LioCallLioTransportClient: Sendable {
    func requestTicket(_ request: LioCallLioTicketRequest) async throws -> LioCallLioSessionTicket
    func connect(ticket: LioCallLioSessionTicket) async throws -> AsyncStream<LioCallLioTransportEvent>
    func sendControl(_ signal: LioCallLioControlSignal) async
    func disconnect(reason: LioCallLioEndReason) async
}

// MARK: - Live WebSocket / WebRTC Control-Plane Adapter (Fail-Closed + 1.8s Offline Fallback)

public enum LioCallLioTransportError: Error, Equatable, Sendable {
    case featureDisabled
    case unauthenticated
    case invalidEndpoint
    case nonCompliantTicket
    case handshakeTimeout
}

/// Production WebRTC/WebSocket control-plane adapter aligned with `Qwen-Audio-4-Live` (`/api-ws/v1/live`),
/// `gemini-live-1` backup track, and Track 3 zero-cost on-device offline fallback.
///
/// Security invariants:
/// - Tickets and tokens travel strictly in `Authorization` or `Sec-WebSocket-Protocol` headers (never URL query params).
/// - Fails closed on any provider outside `LioVoiceLensFeature.allowedProviders`.
/// - Zero disk storage of audio or transcript payloads (`Cache-Control: no-store`).
public actor LioCallLioLiveTransportClient: LioCallLioTransportClient {
    public static let ticketPath = "/v1/voice/call-lio/ticket"
    public static let liveWSPath = "/api-ws/v1/live"
    public static let handshakeTimeoutSeconds: TimeInterval = 1.8

    private var baseEndpoint: URL?
    private var bearerProvider: (@Sendable () async -> String?)?
    private let session: URLSession
    private var webSocketTask: URLSessionWebSocketTask?
    private var receiveTask: Task<Void, Never>?
    private var eventContinuation: AsyncStream<LioCallLioTransportEvent>.Continuation?

    public init(
        baseEndpoint: URL? = nil,
        bearerProvider: (@Sendable () async -> String?)? = nil,
        session: URLSession = .shared
    ) {
        self.baseEndpoint = baseEndpoint
        self.bearerProvider = bearerProvider
        self.session = session
    }

    /// Updates authenticated host endpoint & bearer provider (wired on sign-in, cleared to nil on sign-out).
    public func configureSession(
        baseEndpoint: URL?,
        bearerProvider: (@Sendable () async -> String?)?
    ) {
        self.baseEndpoint = baseEndpoint
        self.bearerProvider = bearerProvider
    }

    public func hasConfiguredSession() -> Bool {
        baseEndpoint != nil && bearerProvider != nil
    }

    public func requestTicket(_ request: LioCallLioTicketRequest) async throws -> LioCallLioSessionTicket {
        guard let baseEndpoint,
              let scheme = baseEndpoint.scheme?.lowercased(),
              scheme == "https" || (scheme == "http" && baseEndpoint.host == "127.0.0.1") else {
            return Self.makeOfflineTrack3Ticket()
        }
        guard let token = await bearerProvider?(), !token.isEmpty else {
            return Self.makeOfflineTrack3Ticket()
        }

        let ticketURL = baseEndpoint.appendingPathComponent(Self.ticketPath.trimmingCharacters(in: CharacterSet(charactersIn: "/")))
        var urlRequest = URLRequest(url: ticketURL)
        urlRequest.httpMethod = "POST"
        urlRequest.timeoutInterval = Self.handshakeTimeoutSeconds
        urlRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
        urlRequest.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        urlRequest.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        urlRequest.httpBody = try JSONSerialization.data(withJSONObject: request.jsonBody())

        do {
            let (data, response) = try await session.data(for: urlRequest)
            guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
                return Self.makeOfflineTrack3Ticket()
            }
            guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                return Self.makeOfflineTrack3Ticket()
            }
            let sessionID = (obj["session_id"] as? String) ?? UUID().uuidString
            let rawTrack = (obj["track"] as? String) ?? LioCallLioTrack.qwenAudio4Live.rawValue
            let track = LioCallLioTrack(rawValue: rawTrack) ?? .qwenAudio4Live
            let providerRegion = (obj["provider_region"] as? String) ?? "dashscope_sg"
            let rawWS = (obj["ws_url"] as? String).flatMap(URL.init(string:))
            let rawWebRTC = (obj["webrtc_url"] as? String).flatMap(URL.init(string:))
            let subprotocol = (obj["ws_subprotocol"] as? String) ?? LioCallLioSessionTicket.defaultSubprotocol
            let ephemeral = (obj["ticket"] as? String) ?? ""
            let remaining = (obj["remaining_seconds"] as? Int) ?? 300
            let ticket = LioCallLioSessionTicket(
                sessionID: sessionID,
                track: track,
                providerRegion: providerRegion,
                wsURL: rawWS,
                wsSubprotocol: subprotocol,
                webrtcSignalingURL: rawWebRTC,
                ephemeralToken: ephemeral,
                remainingSeconds: remaining
            )
            guard ticket.isCompliantAndSafe else {
                throw LioCallLioTransportError.nonCompliantTicket
            }
            return ticket
        } catch let error as LioCallLioTransportError {
            throw error
        } catch {
            // 1.8s handshake timeout or offline network gracefully falls back to $0 Track 3.
            return Self.makeOfflineTrack3Ticket()
        }
    }

    public func connect(ticket: LioCallLioSessionTicket) async throws -> AsyncStream<LioCallLioTransportEvent> {
        guard ticket.isCompliantAndSafe else {
            throw LioCallLioTransportError.nonCompliantTicket
        }
        await disconnect(reason: .userHangup)

        return AsyncStream { continuation in
            self.eventContinuation = continuation
            continuation.onTermination = { [weak self] _ in
                Task { await self?.cancelActiveReceiveTask() }
            }
            if ticket.track == .onDeviceOffline || ticket.wsURL == nil {
                continuation.yield(.connected(track: .onDeviceOffline, sessionID: ticket.sessionID))
                return
            }
            guard let wsURL = ticket.wsURL else {
                continuation.yield(.connected(track: .onDeviceOffline, sessionID: ticket.sessionID))
                return
            }
            var request = URLRequest(url: wsURL)
            request.timeoutInterval = Self.handshakeTimeoutSeconds
            request.setValue(ticket.subprotocolHeaders.joined(separator: ", "), forHTTPHeaderField: "Sec-WebSocket-Protocol")
            let task = self.session.webSocketTask(with: request)
            self.webSocketTask = task
            task.resume()
            continuation.yield(.connected(track: ticket.track, sessionID: ticket.sessionID))
            self.receiveTask?.cancel()
            self.receiveTask = Task { [weak self] in
                await self?.receiveLoop(task: task, continuation: continuation)
            }
        }
    }

    private func cancelActiveReceiveTask() {
        receiveTask?.cancel()
        receiveTask = nil
    }

    public func sendControl(_ signal: LioCallLioControlSignal) async {
        guard let webSocketTask else { return }
        guard let data = try? JSONSerialization.data(withJSONObject: signal.toJSONPayload()),
              let text = String(data: data, encoding: .utf8) else {
            return
        }
        try? await webSocketTask.send(.string(text))
    }

    public func disconnect(reason: LioCallLioEndReason) async {
        receiveTask?.cancel()
        receiveTask = nil
        if let task = webSocketTask {
            if let data = try? JSONSerialization.data(withJSONObject: LioCallLioControlSignal.close(reason: reason).toJSONPayload()),
               let text = String(data: data, encoding: .utf8) {
                try? await task.send(.string(text))
            }
            task.cancel(with: .normalClosure, reason: nil)
            webSocketTask = nil
        }
        eventContinuation?.finish()
        eventContinuation = nil
    }

    private func receiveLoop(
        task: URLSessionWebSocketTask,
        continuation: AsyncStream<LioCallLioTransportEvent>.Continuation
    ) async {
        while !Task.isCancelled {
            do {
                let message = try await task.receive()
                if case .string(let text) = message,
                   let data = text.data(using: .utf8),
                   let event = Self.parseIncomingJSON(data) {
                    continuation.yield(event)
                }
            } catch {
                continuation.yield(.disconnected(reason: .networkDropped))
                continuation.finish()
                return
            }
        }
    }

    /// Parses inbound JSON events from `/api-ws/v1/live` (or WebRTC DataChannel) safely & fail-closed.
    public static func parseIncomingJSON(_ data: Data) -> LioCallLioTransportEvent? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = obj["type"] as? String else {
            return nil
        }
        switch type {
        case "caption":
            guard let text = obj["text"] as? String else { return nil }
            let speakerIsUser = (obj["speaker"] as? String) == "user"
            let isFinal = (obj["is_final"] as? Bool) ?? true
            return .caption(speakerIsUser: speakerIsUser, text: text, isFinal: isFinal)
        case "avatar.state":
            guard let raw = obj["state"] as? String,
                  let state = LioCallLioAvatarState(rawValue: raw) else { return nil }
            return .avatarStateChanged(state)
        case "tool.start":
            guard let rawTool = obj["tool"] as? String,
                  let allowed = LioCallLioAllowedTool.validated(rawTool) else { return nil }
            return .toolCallStarted(tool: allowed)
        case "tool.result":
            let spoken = (obj["spoken_summary"] as? String) ?? ""
            let rawBlocks = (obj["visual_blocks"] as? [[String: Any]]) ?? []
            let cards = rawBlocks.compactMap(parseVisualCard(_:))
            return .toolCallCompleted(spokenSummary: spoken, cards: cards)
        case "session.standby":
            let halfRate = (obj["half_rate"] as? Bool) ?? true
            return .standbyEntered(halfRate: halfRate)
        case "session.resumed":
            return .standbyResumed
        case "network.quality":
            return .networkQualityChanged(isWeak: (obj["is_weak"] as? Bool) ?? false)
        case "session.reconnecting":
            return .reconnecting
        case "session.reconnected":
            return .reconnected
        case "wallet.balance":
            guard let remaining = obj["remaining_seconds"] as? Int else { return nil }
            return .balanceUpdated(remainingSeconds: max(0, remaining))
        default:
            return nil
        }
    }

    private static func parseVisualCard(_ dict: [String: Any]) -> LioCallLioVisualCard? {
        guard let kind = dict["kind"] as? String,
              let id = dict["id"] as? String, !id.isEmpty else {
            return nil
        }
        switch kind {
        case "official_knowledge":
            let title = (dict["title"] as? String) ?? ""
            let summary = (dict["summary"] as? String) ?? ""
            let source = (dict["source_label"] as? String) ?? ""
            let rawURL = (dict["official_url"] as? String).flatMap(URL.init(string:))
            let safeURL = LioCallLioCompliance.isSafeOfficialURL(rawURL) ? rawURL : nil
            return .officialKnowledge(id: id, title: title, summary: summary, sourceLabel: source, officialURL: safeURL)
        case "attraction_ticket":
            let venue = (dict["venue_name"] as? String) ?? ""
            let window = (dict["release_window"] as? String) ?? ""
            let note = (dict["official_only_note"] as? String) ?? ""
            let rawURL = (dict["official_url"] as? String).flatMap(URL.init(string:))
            // P2-5: Strict ADR-0018 official venue whitelist only!
            let safeURL = LioCallLioCompliance.isOfficialTicketURL(rawURL) ? rawURL : nil
            return .attractionTicket(id: id, venueName: venue, releaseWindow: window, officialOnlyNote: note, officialURL: safeURL)
        case "show_card":
            let rawCat = (dict["category"] as? String) ?? "general"
            let cat = LioCallLioShowCardCategory(rawValue: rawCat) ?? .general
            let zh = (dict["chinese_main"] as? String) ?? ""
            let detail = (dict["pinyin_or_detail"] as? String) ?? ""
            let meaning = (dict["localized_meaning"] as? String) ?? ""
            let caution = dict["caution_note"] as? String
            return .showCard(id: id, category: cat, chineseMain: zh, pinyinOrDetail: detail, localizedMeaning: meaning, cautionNote: caution)
        case "trip_draft":
            let draftID = (dict["draft_id"] as? String) ?? id
            let summary = (dict["summary"] as? String) ?? ""
            let changes = (dict["changes"] as? [String]) ?? []
            // Always starts strictly in `.pendingConfirmation` so voice alone can never mutate an itinerary.
            return .tripDraft(id: id, draftID: draftID, summary: summary, changes: changes, status: .pendingConfirmation)
        default:
            return nil
        }
    }

    public static func makeOfflineTrack3Ticket(remainingSeconds: Int = 300) -> LioCallLioSessionTicket {
        LioCallLioSessionTicket(
            sessionID: "local-\(UUID().uuidString)",
            track: .onDeviceOffline,
            providerRegion: "ios_on_device",
            wsURL: nil,
            ephemeralToken: "",
            remainingSeconds: remainingSeconds
        )
    }
}
