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
              provenance.isCompliantGB45438,
              Self.isValidWebSocketSubprotocolToken(wsSubprotocol) else {
            return false
        }
        if !ephemeralToken.isEmpty {
            guard Self.isValidWebSocketSubprotocolToken(ephemeralToken) else {
                return false
            }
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

    /// RFC 6455 / RFC 9110 HTTP `token` validation for `Sec-WebSocket-Protocol` values (P2-1):
    /// rejects whitespace, CR/LF, commas, `=`, quotes, slashes, control chars, and non-ASCII characters.
    public static func isValidWebSocketSubprotocolToken(_ value: String) -> Bool {
        guard !value.isEmpty else { return false }
        let forbidden: Set<UInt32> = [
            0x22, // "
            0x28, 0x29, // ( )
            0x2C, // ,
            0x2F, // /
            0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, // : ; < = > ? @
            0x5B, 0x5C, 0x5D, // [ \ ]
            0x7B, 0x7D, // { }
        ]
        for scalar in value.unicodeScalars {
            let v = scalar.value
            if v <= 0x20 || v >= 0x7F || forbidden.contains(v) {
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
        var body: [String: Any] = [
            "lang": language.wireCode,
            "locale": language.wireCode,
            "vad_mode": pickupMode.wireValue,
            "client_protocol": "qwen-audio-4-live",
            "supports_webrtc": true,
            "raw_audio_persistence": false,
        ]
        if let ctx = audioGuideContext {
            body["audio_guide"] = [
                "tour_id": ctx.tourID,
                "waypoint_id": ctx.waypointID,
                "place_id": ctx.placeID,
                "city": ctx.city.rawValue,
            ]
        }
        return body
    }
}

public enum LioCallLioTransportEvent: Equatable, Sendable {
    case connected(track: LioCallLioTrack, sessionID: String)
    case caption(speakerIsUser: Bool, text: String, isFinal: Bool)
    case avatarStateChanged(LioCallLioAvatarState)
    case toolCallStarted(tool: LioCallLioAllowedTool)
    case toolCallCompleted(spokenSummary: String, cards: [LioCallLioVisualCard])
    case safetyNotices([String])
    case audioDelta(pcm16Data: Data, sampleRate: Int, responseID: String?)
    case audioClear(responseID: String?)
    case standbyEntered(halfRate: Bool)
    case standbyResumed
    case networkQualityChanged(isWeak: Bool)
    case reconnecting
    case reconnected
    case balanceUpdated(remainingSeconds: Int)
    case connectionFailed(LioCallLioConnectionFailureReason)
    case disconnected(reason: LioCallLioEndReason)
}

/// Outbound control & audio frames exchanged over `/api-ws/v1/live` (or WebRTC DataChannel).
public enum LioCallLioControlSignal: Equatable, Sendable {
    case setPickupMode(LioCallLioPickupMode)
    case setMuted(Bool)
    case audioAppend(pcm16Base64: String)
    case audioCommit
    case audioInterrupt
    case enterStandby(reason: String)
    case resumeFromStandby
    case bargeIn(clearQueueMs: Double)
    case confirmTripDraft(draftID: String)
    case discardTripDraft(draftID: String)
    case close(reason: LioCallLioEndReason)

    public func toJSONPayload() -> [String: Any] {
        switch self {
        case .setPickupMode(let mode):
            ["type": "session.config", "vad_mode": mode.wireValue]
        case .setMuted(let muted):
            ["type": "audio.mute", "muted": muted]
        case .audioAppend(let pcm16Base64):
            ["type": "audio.append", "pcm16_b64": pcm16Base64]
        case .audioCommit:
            ["type": "audio.commit"]
        case .audioInterrupt:
            ["type": "audio.interrupt"]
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
    func sendAudioPCM16(_ pcm16Data: Data) async
    func commitAudio() async
    func interruptAudio() async
    func disconnect(reason: LioCallLioEndReason) async
}

public extension LioCallLioTransportClient {
    func sendAudioPCM16(_ pcm16Data: Data) async {
        guard !pcm16Data.isEmpty else { return }
        await sendControl(.audioAppend(pcm16Base64: LioCallLioPCM16Codec.encodeBase64(pcm16Data)))
    }

    func commitAudio() async {
        await sendControl(.audioCommit)
    }

    func interruptAudio() async {
        await sendControl(.audioInterrupt)
    }
}

// MARK: - Live WebSocket / WebRTC Control-Plane Adapter (Fail-Closed + Strict Media-Ready ACK)

public enum LioCallLioTransportError: Error, Equatable, Sendable {
    case featureDisabled
    case unauthenticated
    case invalidEndpoint
    case nonCompliantTicket
    case invalidTicketResponse
    case insufficientBalance
    case serviceUnavailable
    case httpStatus(Int)
    case handshakeTimeout
    case networkUnavailable

    public var failureReason: LioCallLioConnectionFailureReason {
        switch self {
        case .unauthenticated: .unauthenticated
        case .invalidEndpoint: .invalidEndpoint
        case .insufficientBalance: .insufficientBalance
        case .featureDisabled, .serviceUnavailable: .serviceUnavailable
        case .nonCompliantTicket: .nonCompliantTicket
        case .handshakeTimeout: .mediaReadyTimeout
        case .invalidTicketResponse, .httpStatus, .networkUnavailable: .networkFailed
        }
    }
}

/// Production WebRTC/WebSocket full-duplex adapter aligned with WP-12a single ticket contract (`/v1/voice/call-lio/ticket`)
/// and strict media-ready ACK state machine (RT-06) + 5-class visual card decoding (RT-07).
///
/// Security & correctness invariants:
/// - Tickets and tokens travel strictly in `Authorization` or `Sec-WebSocket-Protocol` headers (never URL query params).
/// - Fails closed on any provider outside `LioVoiceLensFeature.allowedProviders`.
/// - NEVER announces `.connected` before receiving an explicit media-ready ACK (`media.ready` or `session.ready` with `media_ready: true`).
/// - NEVER forges a fake 300s offline balance when cloud auth/ticket/network fails.
/// - Zero disk storage of audio or transcript frames (`Cache-Control: no-store`).
public actor LioCallLioLiveTransportClient: LioCallLioTransportClient {
    public static let ticketPath = "/v1/voice/call-lio/ticket"
    public static let liveWSPath = "/api-ws/v1/live"
    public static let handshakeTimeoutSeconds: TimeInterval = 5.0
    public static let defaultMediaReadyTimeoutSeconds: TimeInterval = 5.0
    public static let maxDownlinkChunkBytes: Int = 524_288

    private var baseEndpoint: URL?
    private var bearerProvider: (@Sendable () async -> String?)?
    private let session: URLSession
    private let mediaReadyTimeoutSeconds: TimeInterval
    private var webSocketTask: URLSessionWebSocketTask?
    private var receiveTask: Task<Void, Never>?
    private var mediaReadyWatchdogTask: Task<Void, Never>?
    private var eventContinuation: AsyncStream<LioCallLioTransportEvent>.Continuation?
    private var mediaReadyConfirmed: Bool = false
    private var activeLanguage: LioLanguage = .english

    public init(
        baseEndpoint: URL? = nil,
        bearerProvider: (@Sendable () async -> String?)? = nil,
        session: URLSession = .shared,
        mediaReadyTimeoutSeconds: TimeInterval = defaultMediaReadyTimeoutSeconds
    ) {
        self.baseEndpoint = baseEndpoint
        self.bearerProvider = bearerProvider
        self.session = session
        self.mediaReadyTimeoutSeconds = max(0.05, mediaReadyTimeoutSeconds)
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
        activeLanguage = request.language
        guard let baseEndpoint,
              let scheme = baseEndpoint.scheme?.lowercased(),
              scheme == "https" || (scheme == "http" && baseEndpoint.host == "127.0.0.1") else {
            throw LioCallLioTransportError.invalidEndpoint
        }
        guard let token = await bearerProvider?(), !token.isEmpty else {
            throw LioCallLioTransportError.unauthenticated
        }

        let ticketURL = baseEndpoint.appendingPathComponent(Self.ticketPath.trimmingCharacters(in: CharacterSet(charactersIn: "/")))
        var urlRequest = URLRequest(url: ticketURL)
        urlRequest.httpMethod = "POST"
        urlRequest.timeoutInterval = Self.handshakeTimeoutSeconds
        urlRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
        urlRequest.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        urlRequest.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        urlRequest.httpBody = try JSONSerialization.data(withJSONObject: request.jsonBody())

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: urlRequest)
        } catch let urlError as URLError where urlError.code == .timedOut {
            throw LioCallLioTransportError.handshakeTimeout
        } catch {
            throw LioCallLioTransportError.networkUnavailable
        }

        guard let http = response as? HTTPURLResponse else {
            throw LioCallLioTransportError.invalidTicketResponse
        }
        guard (200...299).contains(http.statusCode) else {
            switch http.statusCode {
            case 401, 403:
                throw LioCallLioTransportError.unauthenticated
            case 402:
                throw LioCallLioTransportError.insufficientBalance
            case 503:
                throw LioCallLioTransportError.serviceUnavailable
            default:
                throw LioCallLioTransportError.httpStatus(http.statusCode)
            }
        }

        return try Self.parseTicketResponseData(data)
    }

    /// Strict parser for WP-12a single ticket contract:
    /// `{session_id, track, provider_region, ws_url, ws_subprotocol, webrtc_url, ticket, remaining_seconds}`.
    /// Fails closed on missing fields, non-compliant providers, or query-embedded credentials.
    public static func parseTicketResponseData(_ data: Data) throws -> LioCallLioSessionTicket {
        guard let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw LioCallLioTransportError.invalidTicketResponse
        }
        let obj: [String: Any] = {
            if root["session_id"] != nil { return root }
            if let nested = root["data"] as? [String: Any] { return nested }
            return root
        }()

        guard let sessionID = (obj["session_id"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !sessionID.isEmpty,
              let rawTrack = obj["track"] as? String,
              let track = LioCallLioTrack.parseWire(rawTrack),
              let providerRegion = (obj["provider_region"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !providerRegion.isEmpty else {
            throw LioCallLioTransportError.invalidTicketResponse
        }

        guard let remainingSeconds = Self.parseNonNegativeInt(obj["remaining_seconds"]) else {
            throw LioCallLioTransportError.invalidTicketResponse
        }

        let rawWSString = (obj["ws_url"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
        let rawWS = rawWSString.flatMap { $0.isEmpty ? nil : URL(string: $0) }
        let rawWebRTCString = (obj["webrtc_url"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
        let rawWebRTC = rawWebRTCString.flatMap { $0.isEmpty ? nil : URL(string: $0) }
        let subprotocol = ((obj["ws_subprotocol"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines))
            .flatMap { $0.isEmpty ? nil : $0 } ?? LioCallLioSessionTicket.defaultSubprotocol
        let ephemeral = (obj["ticket"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""

        // Cloud tracks MUST supply both a valid WS URL and a non-empty single-use ticket.
        if !track.isZeroCostOnDevice {
            guard rawWS != nil, !ephemeral.isEmpty else {
                throw LioCallLioTransportError.invalidTicketResponse
            }
        }

        let ticket = LioCallLioSessionTicket(
            sessionID: sessionID,
            track: track,
            providerRegion: providerRegion,
            wsURL: rawWS,
            wsSubprotocol: subprotocol,
            webrtcSignalingURL: rawWebRTC,
            ephemeralToken: ephemeral,
            remainingSeconds: remainingSeconds
        )
        guard ticket.isCompliantAndSafe else {
            throw LioCallLioTransportError.nonCompliantTicket
        }
        return ticket
    }

    public func connect(ticket: LioCallLioSessionTicket) async throws -> AsyncStream<LioCallLioTransportEvent> {
        guard ticket.isCompliantAndSafe else {
            throw LioCallLioTransportError.nonCompliantTicket
        }
        if !ticket.track.isZeroCostOnDevice {
            guard ticket.wsURL != nil, !ticket.ephemeralToken.isEmpty else {
                throw LioCallLioTransportError.nonCompliantTicket
            }
        }
        await disconnect(reason: .userHangup)
        mediaReadyConfirmed = false

        return AsyncStream { continuation in
            self.eventContinuation = continuation
            continuation.onTermination = { [weak self] _ in
                Task { await self?.cancelActiveReceiveTask() }
            }
            if ticket.track == .onDeviceOffline {
                self.mediaReadyConfirmed = true
                continuation.yield(.connected(track: .onDeviceOffline, sessionID: ticket.sessionID))
                return
            }
            guard let wsURL = ticket.wsURL else {
                continuation.yield(.connectionFailed(.nonCompliantTicket))
                continuation.finish()
                return
            }
            var request = URLRequest(url: wsURL)
            request.timeoutInterval = Self.handshakeTimeoutSeconds
            request.setValue(ticket.subprotocolHeaders.joined(separator: ", "), forHTTPHeaderField: "Sec-WebSocket-Protocol")
            let task = self.session.webSocketTask(with: request)
            self.webSocketTask = task
            task.resume()
            // RT-06 IRON LAW: NEVER yield `.connected` on `task.resume()`!
            // Connection transitions to `.connected` ONLY after receiving an explicit media-ready ACK in `receiveLoop`.
            self.receiveTask?.cancel()
            self.receiveTask = Task { [weak self] in
                await self?.receiveLoop(task: task, ticket: ticket, continuation: continuation)
            }
            self.mediaReadyWatchdogTask?.cancel()
            let timeoutSeconds = self.mediaReadyTimeoutSeconds
            self.mediaReadyWatchdogTask = Task { [weak self] in
                do {
                    try await Task.sleep(for: .seconds(timeoutSeconds))
                } catch {
                    return
                }
                await self?.handleMediaReadyTimeout(expectedTask: task, continuation: continuation)
            }
        }
    }

    private func handleMediaReadyTimeout(
        expectedTask: URLSessionWebSocketTask,
        continuation: AsyncStream<LioCallLioTransportEvent>.Continuation
    ) {
        guard !mediaReadyConfirmed, webSocketTask === expectedTask else { return }
        receiveTask?.cancel()
        receiveTask = nil
        expectedTask.cancel(with: .goingAway, reason: nil)
        webSocketTask = nil
        continuation.yield(.connectionFailed(.mediaReadyTimeout))
        continuation.finish()
        eventContinuation = nil
    }

    private func cancelActiveReceiveTask() {
        receiveTask?.cancel()
        receiveTask = nil
        mediaReadyWatchdogTask?.cancel()
        mediaReadyWatchdogTask = nil
    }

    public func sendControl(_ signal: LioCallLioControlSignal) async {
        guard let webSocketTask else { return }
        guard let data = try? JSONSerialization.data(withJSONObject: signal.toJSONPayload()),
              let text = String(data: data, encoding: .utf8) else {
            return
        }
        try? await webSocketTask.send(.string(text))
    }

    public func sendAudioPCM16(_ pcm16Data: Data) async {
        guard mediaReadyConfirmed, !pcm16Data.isEmpty else { return }
        await sendControl(.audioAppend(pcm16Base64: LioCallLioPCM16Codec.encodeBase64(pcm16Data)))
    }

    public func commitAudio() async {
        guard mediaReadyConfirmed else { return }
        await sendControl(.audioCommit)
    }

    public func interruptAudio() async {
        guard mediaReadyConfirmed else { return }
        await sendControl(.audioInterrupt)
    }

    public func disconnect(reason: LioCallLioEndReason) async {
        receiveTask?.cancel()
        receiveTask = nil
        mediaReadyWatchdogTask?.cancel()
        mediaReadyWatchdogTask = nil
        mediaReadyConfirmed = false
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
        ticket: LioCallLioSessionTicket,
        continuation: AsyncStream<LioCallLioTransportEvent>.Continuation
    ) async {
        while !Task.isCancelled {
            do {
                let message = try await task.receive()
                let data: Data?
                switch message {
                case .string(let text):
                    data = text.data(using: .utf8)
                case .data(let binary):
                    data = binary
                @unknown default:
                    data = nil
                }
                guard let data else { continue }
                let events = Self.parseIncomingEvents(
                    data,
                    defaultTrack: ticket.track,
                    defaultSessionID: ticket.sessionID,
                    language: activeLanguage
                )
                for event in events {
                    if case .connected = event {
                        mediaReadyConfirmed = true
                        mediaReadyWatchdogTask?.cancel()
                        mediaReadyWatchdogTask = nil
                    }
                    if case .connectionFailed = event {
                        mediaReadyWatchdogTask?.cancel()
                        mediaReadyWatchdogTask = nil
                        continuation.yield(event)
                        task.cancel(with: .normalClosure, reason: nil)
                        if webSocketTask === task {
                            webSocketTask = nil
                        }
                        continuation.finish()
                        eventContinuation = nil
                        return
                    }
                    continuation.yield(event)
                }
            } catch {
                mediaReadyWatchdogTask?.cancel()
                mediaReadyWatchdogTask = nil
                if !mediaReadyConfirmed {
                    continuation.yield(.connectionFailed(.networkFailed))
                } else {
                    continuation.yield(.disconnected(reason: .networkDropped))
                }
                continuation.finish()
                return
            }
        }
    }

    /// Parses inbound JSON events from `/api-ws/v1/live` (or WebRTC DataChannel) safely & fail-closed.
    /// Returns the primary event for legacy single-event callers while `parseIncomingEvents` returns the full sequence.
    public static func parseIncomingJSON(_ data: Data, language: LioLanguage = .english) -> LioCallLioTransportEvent? {
        parseIncomingEvents(data, language: language).first
    }

    /// Parses an inbound JSON frame into 0..N ordered transport events (e.g. `tool.result` + mandatory `safety_notices`).
    public static func parseIncomingEvents(
        _ data: Data,
        defaultTrack: LioCallLioTrack = .qwenAudio4Live,
        defaultSessionID: String = "",
        language: LioLanguage = .english
    ) -> [LioCallLioTransportEvent] {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = obj["type"] as? String else {
            return []
        }
        switch type {
        case "media.ready":
            if let explicitFlag = obj["media_ready"] as? Bool, !explicitFlag {
                return []
            }
            let resolvedTrack = (obj["track"] as? String).flatMap(LioCallLioTrack.parseWire(_:)) ?? defaultTrack
            let resolvedSID = (obj["session_id"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? defaultSessionID
            return [.connected(track: resolvedTrack, sessionID: resolvedSID)]
        case "session.ready", "session.updated":
            guard (obj["media_ready"] as? Bool) == true else {
                return []
            }
            let resolvedTrack = (obj["track"] as? String).flatMap(LioCallLioTrack.parseWire(_:)) ?? defaultTrack
            let resolvedSID = (obj["session_id"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? defaultSessionID
            return [.connected(track: resolvedTrack, sessionID: resolvedSID)]
        case "audio.delta":
            let b64 = (obj["pcm16_b64"] as? String) ?? (obj["delta"] as? String) ?? ""
            guard let pcm16 = LioCallLioPCM16Codec.decodeBase64(b64),
                  pcm16.count <= maxDownlinkChunkBytes else {
                return []
            }
            let rawRate = parseNonNegativeInt(obj["sample_rate"]) ?? Int(LioCallLioPCM16Codec.defaultDownlinkSampleRate)
            let clampedRate = min(max(rawRate, 8_000), 48_000)
            let responseID = (obj["response_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            return [.audioDelta(pcm16Data: pcm16, sampleRate: clampedRate, responseID: responseID)]
        case "audio.clear":
            let responseID = (obj["response_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            return [.audioClear(responseID: responseID)]
        case "caption":
            guard let text = obj["text"] as? String else { return [] }
            let speakerIsUser = (obj["speaker"] as? String) == "user"
            let isFinal = (obj["is_final"] as? Bool) ?? true
            return [.caption(speakerIsUser: speakerIsUser, text: text, isFinal: isFinal)]
        case "avatar.state":
            guard let raw = obj["state"] as? String,
                  let state = LioCallLioAvatarState(rawValue: raw) else { return [] }
            return [.avatarStateChanged(state)]
        case "tool.start":
            guard let rawTool = obj["tool"] as? String,
                  let allowed = LioCallLioAllowedTool.validated(rawTool) else { return [] }
            return [.toolCallStarted(tool: allowed)]
        case "tool.result":
            let spoken = (obj["spoken_summary"] as? String) ?? ""
            let rawBlocks = (obj["visual_blocks"] as? [[String: Any]]) ?? []
            let safetyNotices = parseStringList(obj["safety_notices"])
            var cards: [LioCallLioVisualCard] = []
            for (index, block) in rawBlocks.enumerated() {
                if let card = parseVisualCard(block, index: index, extraSafetyNotices: safetyNotices, language: language) {
                    cards.append(card)
                }
            }
            // RT-07: Never lose mandatory `safety_notices` even when `visual_blocks` is empty.
            if cards.isEmpty && !safetyNotices.isEmpty {
                let hash = stableFNV1aHex(safetyNotices.joined(separator: "|"))
                cards.append(
                    .safetyNotice(
                        id: "safety-notice-\(hash)",
                        title: LioCallLioMediaCopy.cardSafetyNoticeTag.text(language),
                        notices: safetyNotices
                    )
                )
            }
            var out: [LioCallLioTransportEvent] = [.toolCallCompleted(spokenSummary: spoken, cards: cards)]
            if !safetyNotices.isEmpty {
                out.append(.safetyNotices(safetyNotices))
            }
            return out
        case "session.standby":
            let halfRate = (obj["half_rate"] as? Bool) ?? true
            return [.standbyEntered(halfRate: halfRate)]
        case "session.resumed":
            return [.standbyResumed]
        case "network.quality":
            return [.networkQualityChanged(isWeak: (obj["is_weak"] as? Bool) ?? false)]
        case "session.reconnecting":
            return [.reconnecting]
        case "session.reconnected":
            return [.reconnected]
        case "wallet.balance":
            guard let remaining = parseNonNegativeInt(obj["remaining_seconds"]) else { return [] }
            return [.balanceUpdated(remainingSeconds: remaining)]
        case "session.error", "error":
            let code = ((obj["code"] as? String) ?? "").lowercased()
            if code == "unauthorized" || code == "auth_failed" {
                return [.connectionFailed(.unauthenticated)]
            }
            if code == "insufficient_balance" || code == "balance_exhausted" {
                return [.connectionFailed(.insufficientBalance)]
            }
            if code == "service_unavailable" || code == "call_lio_disabled" {
                return [.connectionFailed(.serviceUnavailable)]
            }
            return [.connectionFailed(.networkFailed)]
        default:
            return []
        }
    }

    /// Unified RT-07 + RT-26 parser covering all 5 backend visual card families plus legacy shapes and zero-drop fallback:
    /// 1. `kb_knowledge_card` / `kb_source_card` / `official_knowledge`
    /// 2. `booking_rule_card` / `attraction_ticket` (8-language localized `requirement`, weekdays, holidays & stale priority)
    /// 3. `place_info_card`
    /// 4. `showcard` / `allergy_safety_card` / `show_card`
    /// 5. `trip_draft_card` / `trip_draft` (strictly `.pendingConfirmation`, 8-language localized summary/changes)
    /// 6. Any unrecognized card with readable text degrades to `.safetyNotice` instead of being dropped.
    public static func parseVisualCard(
        _ dict: [String: Any],
        index: Int = 0,
        extraSafetyNotices: [String] = [],
        language: LioLanguage = .english
    ) -> LioCallLioVisualCard? {
        let rawKind = ((dict["block_kind"] as? String) ?? (dict["kind"] as? String) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
        guard !rawKind.isEmpty else {
            return makeFallbackSafetyCardIfReadable(dict, index: index, extraSafetyNotices: extraSafetyNotices, language: language)
        }

        switch rawKind {
        case "official_knowledge", "kb_knowledge_card", "kb_source_card":
            let title = nonEmptyString(dict["title"]) ?? nonEmptyString(dict["domain"]) ?? ""
            var summary = nonEmptyString(dict["summary"]) ?? ""
            let steps = parseStringList(dict["actionable_steps"])
            if summary.isEmpty && !steps.isEmpty {
                summary = steps.joined(separator: " · ")
            }
            let id = nonEmptyString(dict["id"])
                ?? nonEmptyString(dict["entry_id"])
                ?? "kb-card-\(stableFNV1aHex("\(title)|\(summary)|\(index)"))"
            let source = nonEmptyString(dict["source_label"])
                ?? nonEmptyString(dict["source_tier"])
                ?? nonEmptyString(dict["evidence_level"])
                ?? nonEmptyString(dict["domain"])
                ?? ""
            let safeURL = resolveFirstSafeURL(
                single: dict["official_url"],
                list: dict["official_urls"],
                validator: LioCallLioCompliance.isSafeOfficialURL(_:)
            )
            return .officialKnowledge(id: id, title: title, summary: summary, sourceLabel: source, officialURL: safeURL)

        case "attraction_ticket", "booking_rule_card":
            let venue = nonEmptyString(dict["venue_name"])
                ?? nonEmptyString(dict["title"])
                ?? ""
            let id = nonEmptyString(dict["id"])
                ?? nonEmptyString(dict["rule_id"])
                ?? "booking-rule-\(stableFNV1aHex("\(venue)|\(index)"))"
            let officialOnly = (dict["official_only"] as? Bool) ?? false
            let recheckRequired = (dict["recheck_required"] as? Bool) ?? false
            let requirement = (nonEmptyString(dict["requirement"]) ?? "").lowercased()
            let releaseWindow = buildBookingReleaseWindow(
                dict: dict,
                requirement: requirement,
                recheckRequired: recheckRequired,
                language: language
            )
            let officialNote = buildBookingOfficialNote(
                dict: dict,
                requirement: requirement,
                officialOnly: officialOnly,
                recheckRequired: recheckRequired,
                language: language
            )
            let safeURL = resolveFirstSafeURL(
                single: dict["official_url"],
                list: dict["official_urls"],
                validator: LioCallLioCompliance.isOfficialTicketURL(_:)
            )
            return .attractionTicket(
                id: id,
                venueName: venue,
                releaseWindow: releaseWindow,
                officialOnlyNote: officialNote,
                officialURL: safeURL
            )

        case "place_info_card":
            let nameZH = nonEmptyString(dict["name_zh"]) ?? ""
            let nameEN = nonEmptyString(dict["name_en"]) ?? ""
            let title = nonEmptyString(dict["title"]) ?? (nameEN.isEmpty ? nameZH : nameEN)
            let placeID = nonEmptyString(dict["place_id"])
                ?? nonEmptyString(dict["id"])
                ?? "place-\(stableFNV1aHex("\(title)|\(nameZH)|\(index)"))"
            let id = nonEmptyString(dict["id"]) ?? placeID
            let city = nonEmptyString(dict["city"]) ?? ""
            let addressZH = nonEmptyString(dict["address_zh"]) ?? ""
            let addressEN = nonEmptyString(dict["address_en"]) ?? ""
            let nearestMetro = nonEmptyString(dict["nearest_metro"])
            let hoursZH = nonEmptyString(dict["hours_zh"])
            let intro = nonEmptyString(dict["intro"]) ?? ""
            let officialOnly = (dict["official_only"] as? Bool) ?? false
            let safeURL = resolveFirstSafeURL(
                single: dict["official_url"],
                list: dict["official_urls"],
                validator: officialOnly
                    ? LioCallLioCompliance.isOfficialTicketURL(_:)
                    : LioCallLioCompliance.isSafeOfficialURL(_:)
            )
            return .placeInfo(
                id: id,
                placeID: placeID,
                title: title,
                nameZH: nameZH,
                city: city,
                addressZH: addressZH,
                addressEN: addressEN,
                nearestMetro: nearestMetro,
                hoursZH: hoursZH,
                intro: intro,
                officialURL: safeURL,
                officialOnly: officialOnly
            )

        case "show_card", "showcard", "allergy_safety_card":
            let rawCat = (nonEmptyString(dict["category"]) ?? nonEmptyString(dict["card_type"]) ?? rawKind).lowercased()
            let category: LioCallLioShowCardCategory = {
                switch rawCat {
                case "allergy", "allergy_safety", "allergy_safety_card": return .allergy
                case "taxi", "taxi_driver": return .taxi
                case "dining", "restaurant_order": return .dining
                default: return .general
                }
            }()
            let zh = nonEmptyString(dict["chinese_main"])
                ?? nonEmptyString(dict["zh_large_text"])
                ?? nonEmptyString(dict["title"])
                ?? ""
            let detail = nonEmptyString(dict["pinyin_or_detail"])
                ?? nonEmptyString(dict["address_zh"])
                ?? ""
            let allergenCodes = parseStringList(dict["allergen_codes"])
            let fallbackTitle: String = {
                guard let t = nonEmptyString(dict["title"]) else { return "" }
                // P2-2: Avoid repeating Chinese `zh_large_text` (or its prefix) as `localizedMeaning`.
                if t == zh || zh.hasPrefix(t) { return "" }
                return t
            }()
            let meaning = nonEmptyString(dict["localized_meaning"])
                ?? nonEmptyString(dict["subtitle"])
                ?? (!allergenCodes.isEmpty
                    ? allergenCodes.map { $0.replacingOccurrences(of: "allergy:", with: "") }.joined(separator: ", ")
                    : fallbackTitle)
            // P2-2: Content-hashed ID prevents cross-turn showcards without `id` from colliding at index 0.
            let id = nonEmptyString(dict["id"])
                ?? nonEmptyString(dict["card_id"])
                ?? "showcard-\(category.rawValue)-\(stableFNV1aHex("\(zh)|\(detail)|\(meaning)"))"
            var cautionParts: [String] = []
            if let note = nonEmptyString(dict["caution_note"]) {
                cautionParts.append(note)
            }
            if let warning = nonEmptyString(dict["allergen_warning"]), !cautionParts.contains(warning) {
                cautionParts.append(warning)
            }
            if category == .allergy {
                for notice in extraSafetyNotices where !cautionParts.contains(notice) {
                    cautionParts.append(notice)
                }
            }
            let caution = cautionParts.isEmpty ? nil : cautionParts.joined(separator: " ")
            return .showCard(
                id: id,
                category: category,
                chineseMain: zh,
                pinyinOrDetail: detail,
                localizedMeaning: meaning,
                cautionNote: caution
            )

        case "trip_draft", "trip_draft_card":
            let title = nonEmptyString(dict["title"]) ?? ""
            let draftID = nonEmptyString(dict["draft_id"])
                ?? nonEmptyString(dict["id"])
                ?? "draft-\(stableFNV1aHex("\(title)|\(index)"))"
            let id = nonEmptyString(dict["id"]) ?? draftID
            let dayIndex = parseNonNegativeInt(dict["day_index"])
            let timeSlot = nonEmptyString(dict["time_slot"])
            let action = nonEmptyString(dict["action"])
            let notes = nonEmptyString(dict["notes"])

            let summary: String = {
                if let explicit = nonEmptyString(dict["summary"]) {
                    return explicit
                }
                var parts: [String] = []
                if let dayIndex, dayIndex > 0 {
                    parts.append(LioCallLioMediaCopy.tripDraftDayLabel(dayIndex, language: language))
                }
                if let timeSlot, let localizedSlot = LioCallLioMediaCopy.tripDraftTimeSlotLabel(timeSlot, language: language) {
                    parts.append(localizedSlot)
                }
                if !title.isEmpty {
                    parts.append(title)
                }
                return parts.isEmpty ? draftID : parts.joined(separator: " · ")
            }()

            var changes = parseStringList(dict["changes"])
            if changes.isEmpty {
                var synthesized: [String] = []
                var headlineParts: [String] = []
                if let action {
                    headlineParts.append(LioCallLioMediaCopy.tripDraftActionLabel(action, language: language))
                }
                if let dayIndex, dayIndex > 0 {
                    headlineParts.append(LioCallLioMediaCopy.tripDraftDayLabel(dayIndex, language: language))
                }
                if let timeSlot, let localizedSlot = LioCallLioMediaCopy.tripDraftTimeSlotLabel(timeSlot, language: language) {
                    headlineParts.append(localizedSlot)
                }
                if !title.isEmpty {
                    headlineParts.append(title)
                }
                if !headlineParts.isEmpty {
                    synthesized.append(headlineParts.joined(separator: " · "))
                }
                if let notes {
                    synthesized.append(notes)
                }
                changes = synthesized
            }
            // Always starts strictly in `.pendingConfirmation` so voice alone can never mutate an itinerary.
            return .tripDraft(id: id, draftID: draftID, summary: summary, changes: changes, status: .pendingConfirmation)

        default:
            return makeFallbackSafetyCardIfReadable(dict, index: index, extraSafetyNotices: extraSafetyNotices, language: language)
        }
    }

    private static func buildBookingReleaseWindow(
        dict: [String: Any],
        requirement: String,
        recheckRequired: Bool,
        language: LioLanguage
    ) -> String {
        // P1-3 / RT-04: Stale `recheck_required` MUST take precedence over any `release_window` string!
        if recheckRequired {
            return LioCallLioMediaCopy.bookingCheckOfficialLatest.text(language)
        }
        if let explicit = nonEmptyString(dict["release_window"]) {
            return explicit
        }
        var parts: [String] = []
        switch requirement {
        case "not_required":
            parts.append(LioCallLioMediaCopy.bookingNoAdvanceRequired.text(language))
        case "booking_or_on_site":
            parts.append(LioCallLioMediaCopy.bookingOrOnSite.text(language))
            if let windowDays = parseNonNegativeInt(dict["window_days"]), windowDays > 0 {
                parts.append(
                    LioCallLioMediaCopy.bookingOpensAhead(
                        days: windowDays,
                        releaseTime: nonEmptyString(dict["release_time"]),
                        language: language
                    )
                )
            }
        default:
            if let windowDays = parseNonNegativeInt(dict["window_days"]), windowDays > 0 {
                parts.append(
                    LioCallLioMediaCopy.bookingOpensAhead(
                        days: windowDays,
                        releaseTime: nonEmptyString(dict["release_time"]),
                        language: language
                    )
                )
            } else if let releaseTime = nonEmptyString(dict["release_time"]) {
                parts.append(LioCallLioMediaCopy.bookingReleasesAt(releaseTime, language: language))
            } else {
                parts.append(LioCallLioMediaCopy.bookingCheckOfficialLatest.text(language))
            }
        }
        let closedWeekdays = parseStringList(dict["closed_weekdays"])
        if !closedWeekdays.isEmpty {
            let formattedDays = closedWeekdays
                .map { LioCallLioMediaCopy.bookingWeekday($0, language: language) }
                .joined(separator: ", ")
            let closedText = "\(LioCallLioMediaCopy.bookingClosedPrefix.text(language)): \(formattedDays)"
            if (dict["open_on_public_holidays"] as? Bool) == true {
                parts.append("\(closedText) (\(LioCallLioMediaCopy.bookingOpenOnHolidays.text(language)))")
            } else {
                parts.append(closedText)
            }
        } else if (dict["open_on_public_holidays"] as? Bool) == true {
            parts.append(LioCallLioMediaCopy.bookingOpenOnHolidays.text(language))
        }
        return parts.joined(separator: " · ")
    }

    private static func buildBookingOfficialNote(
        dict: [String: Any],
        requirement: String,
        officialOnly: Bool,
        recheckRequired: Bool,
        language: LioLanguage
    ) -> String {
        if let explicit = nonEmptyString(dict["official_only_note"]) {
            return explicit
        }
        var parts: [String] = []
        if let channel = nonEmptyString(dict["official_channel_name"]) {
            parts.append(channel)
        }
        if officialOnly {
            if requirement == "not_required" {
                parts.append(LioCallLioMediaCopy.bookingSpecialExhibitionsOfficialNote.text(language))
            } else {
                parts.append(LioCallLioMediaCopy.bookingOfficialOnlyNote.text(language))
            }
        }
        if !recheckRequired {
            let notes = parseStringList(dict["notes"])
            if let firstNote = notes.first {
                parts.append(firstNote)
            }
        }
        return parts.joined(separator: " · ")
    }

    private static func makeFallbackSafetyCardIfReadable(
        _ dict: [String: Any],
        index: Int,
        extraSafetyNotices: [String],
        language: LioLanguage
    ) -> LioCallLioVisualCard? {
        let title = nonEmptyString(dict["title"])
            ?? nonEmptyString(dict["venue_name"])
            ?? LioCallLioMediaCopy.cardSafetyNoticeTag.text(language)
        var lines: [String] = []
        for key in ["summary", "zh_large_text", "chinese_main", "localized_meaning", "allergen_warning", "caution_note", "text", "message"] {
            if let value = nonEmptyString(dict[key]), !lines.contains(value) {
                lines.append(value)
            }
        }
        for notice in extraSafetyNotices where !lines.contains(notice) {
            lines.append(notice)
        }
        guard !lines.isEmpty else { return nil }
        let id = nonEmptyString(dict["id"])
            ?? nonEmptyString(dict["entry_id"])
            ?? nonEmptyString(dict["rule_id"])
            ?? nonEmptyString(dict["place_id"])
            ?? nonEmptyString(dict["draft_id"])
            ?? "fallback-card-\(stableFNV1aHex("\(title)|\(lines.joined(separator: "|"))|\(index)"))"
        return .safetyNotice(id: id, title: title, notices: lines)
    }

    private static func stableFNV1aHex(_ input: String) -> String {
        var hash: UInt64 = 0xcbf29ce484222325
        for byte in input.utf8 {
            hash ^= UInt64(byte)
            hash = hash &* 0x100000001b3
        }
        return String(hash, radix: 16)
    }

    private static func nonEmptyString(_ raw: Any?) -> String? {
        guard let text = raw as? String else { return nil }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    private static func parseNonNegativeInt(_ raw: Any?) -> Int? {
        if let num = raw as? Int {
            return num >= 0 ? num : nil
        }
        if let num = raw as? NSNumber {
            guard CFGetTypeID(num) != CFBooleanGetTypeID() else { return nil }
            let intVal = num.intValue
            return intVal >= 0 ? intVal : nil
        }
        return nil
    }

    private static func parseStringList(_ raw: Any?) -> [String] {
        guard let array = raw as? [Any] else { return [] }
        var result: [String] = []
        for item in array {
            if let text = nonEmptyString(item), !result.contains(text) {
                result.append(text)
            }
        }
        return result
    }

    private static func resolveFirstSafeURL(
        single: Any?,
        list: Any?,
        validator: (URL?) -> Bool
    ) -> URL? {
        if let raw = nonEmptyString(single), let url = URL(string: raw), validator(url) {
            return url
        }
        for raw in parseStringList(list) {
            if let url = URL(string: raw), validator(url) {
                return url
            }
        }
        return nil
    }

    /// Explicitly constructs a Track 3 on-device offline ticket without ever forging cloud minutes.
    public static func makeOfflineTrack3Ticket(remainingSeconds: Int = 0) -> LioCallLioSessionTicket {
        LioCallLioSessionTicket(
            sessionID: "local-\(UUID().uuidString)",
            track: .onDeviceOffline,
            providerRegion: "ios_on_device",
            wsURL: nil,
            ephemeralToken: "",
            remainingSeconds: max(0, remainingSeconds)
        )
    }
}
