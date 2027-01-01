import Foundation
import Testing
@testable import CJLioUser

/// WP-12b (`#3651`) verification suite covering:
/// - RT-06 (iOS): single `/v1/voice/call-lio/ticket` contract, `Sec-WebSocket-Protocol` ticket header,
///   strict media-ready ACK state machine, zero forged 300s offline balance, and true full-duplex PCM16 audio + AEC.
/// - RT-07 (iOS): unified 5-class visual card consumption (`booking_rule_card`, `place_info_card`,
///   `allergy_safety_card`/`showcard`, `trip_draft_card`, `kb_source_card`/`kb_knowledge_card`) + mandatory
///   `safety_notices` + zero silent `compactMap` drops.
/// - RT-26 (iOS): accurate `booking_rule_card` requirement rendering (`not_required` / `booking_or_on_site` / `required`,
///   `open_on_public_holidays`, stale `recheck_required` clock suppression).
@Suite(.serialized) struct CallLioMediaTests {
    // MARK: - Deterministic Test Doubles

    private actor ControlledMediaTransport: LioCallLioTransportClient {
        var ticketResult: Result<LioCallLioSessionTicket, Error>
        var autoEmitConnected: Bool
        var sentControls: [LioCallLioControlSignal] = []
        var sentAudioChunks: [Data] = []
        var commitCount: Int = 0
        var interruptCount: Int = 0
        var disconnectReasons: [LioCallLioEndReason] = []
        private var continuation: AsyncStream<LioCallLioTransportEvent>.Continuation?

        init(ticketResult: Result<LioCallLioSessionTicket, Error>, autoEmitConnected: Bool = false) {
            self.ticketResult = ticketResult
            self.autoEmitConnected = autoEmitConnected
        }

        func requestTicket(_ request: LioCallLioTicketRequest) async throws -> LioCallLioSessionTicket {
            try ticketResult.get()
        }

        func connect(ticket: LioCallLioSessionTicket) async throws -> AsyncStream<LioCallLioTransportEvent> {
            AsyncStream { cont in
                self.continuation = cont
                if self.autoEmitConnected {
                    cont.yield(.connected(track: ticket.track, sessionID: ticket.sessionID))
                }
            }
        }

        func emit(_ event: LioCallLioTransportEvent) {
            continuation?.yield(event)
        }

        func emitServerJSON(_ object: [String: Any], ticket: LioCallLioSessionTicket) throws {
            let data = try JSONSerialization.data(withJSONObject: object)
            let events = LioCallLioLiveTransportClient.parseIncomingEvents(
                data,
                defaultTrack: ticket.track,
                defaultSessionID: ticket.sessionID
            )
            for event in events {
                continuation?.yield(event)
            }
        }

        func sendControl(_ signal: LioCallLioControlSignal) async {
            sentControls.append(signal)
        }

        func sendAudioPCM16(_ pcm16Data: Data) async {
            sentAudioChunks.append(pcm16Data)
            sentControls.append(.audioAppend(pcm16Base64: LioCallLioPCM16Codec.encodeBase64(pcm16Data)))
        }

        func commitAudio() async {
            commitCount += 1
            sentControls.append(.audioCommit)
        }

        func interruptAudio() async {
            interruptCount += 1
            sentControls.append(.audioInterrupt)
        }

        func disconnect(reason: LioCallLioEndReason) async {
            disconnectReasons.append(reason)
            continuation?.finish()
            continuation = nil
        }

        func stats() -> (audioChunks: Int, commits: Int, interrupts: Int, controls: [LioCallLioControlSignal]) {
            (sentAudioChunks.count, commitCount, interruptCount, sentControls)
        }
    }

    private final class MockTicketURLProtocol: URLProtocol, @unchecked Sendable {
        nonisolated(unsafe) static var handler: ((URLRequest) throws -> (HTTPURLResponse, Data))?

        override class func canInit(with request: URLRequest) -> Bool { true }
        override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

        override func startLoading() {
            guard let handler = Self.handler else {
                client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
                return
            }
            do {
                let (response, data) = try handler(request)
                client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
                client?.urlProtocol(self, didLoad: data)
                client?.urlProtocolDidFinishLoading(self)
            } catch {
                client?.urlProtocol(self, didFailWithError: error)
            }
        }

        override func stopLoading() {}
    }

    private static func makeMockURLSession() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [MockTicketURLProtocol.self]
        return URLSession(configuration: config)
    }

    private static func makeValidCloudTicket(remainingSeconds: Int = 420) -> LioCallLioSessionTicket {
        LioCallLioSessionTicket(
            sessionID: "vs_0123456789abcdef0123456789abcdef",
            track: .qwenAudio4Live,
            providerRegion: "dashscope_cn",
            wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live"),
            wsSubprotocol: "g2c.voice.v2",
            webrtcSignalingURL: URL(string: "https://api.go2china.space/v1/voice/webrtc"),
            ephemeralToken: "tkt_shortlived_987654321",
            remainingSeconds: remainingSeconds
        )
    }

    // MARK: - 1. RT-06 Single Ticket Contract & Zero Forged 300s Offline Balance

    @Test func singleTicketContractParsesAllFieldsAndUsesSubprotocolHeaderNeverQuery() async throws {
        var capturedRequest: URLRequest?
        let responseBody: [String: Any] = [
            "session_id": "vs_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "track": "qwen-audio-3.1-realtime-flash",
            "provider_region": "dashscope_cn",
            "ws_url": "wss://api.go2china.space/api-ws/v1/live",
            "ws_subprotocol": "g2c.voice.v2",
            "webrtc_url": "https://api.go2china.space/v1/voice/webrtc",
            "ticket": "ephemeral-one-shot-ticket",
            "remaining_seconds": 145,
        ]
        let responseData = try JSONSerialization.data(withJSONObject: responseBody)
        MockTicketURLProtocol.handler = { req in
            capturedRequest = req
            let http = HTTPURLResponse(
                url: req.url!,
                statusCode: 200,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )!
            return (http, responseData)
        }
        defer { MockTicketURLProtocol.handler = nil }

        let client = LioCallLioLiveTransportClient(
            baseEndpoint: URL(string: "https://api.go2china.space"),
            bearerProvider: { "jwt-bearer-abc" },
            session: Self.makeMockURLSession()
        )
        let ticket = try await client.requestTicket(
            LioCallLioTicketRequest(language: .english, pickupMode: .holdToTalk)
        )

        let req = try #require(capturedRequest)
        #expect(req.httpMethod == "POST")
        #expect(req.url?.path == "/v1/voice/call-lio/ticket")
        #expect(req.value(forHTTPHeaderField: "Authorization") == "Bearer jwt-bearer-abc")
        #expect(req.value(forHTTPHeaderField: "Cache-Control") == "no-store")
        #expect(req.url?.query == nil)

        #expect(ticket.sessionID == "vs_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        #expect(ticket.track == .qwenAudio4Live)
        #expect(ticket.providerRegion == "dashscope_cn")
        #expect(ticket.wsURL?.absoluteString == "wss://api.go2china.space/api-ws/v1/live")
        #expect(ticket.wsSubprotocol == "g2c.voice.v2")
        #expect(ticket.webrtcSignalingURL?.absoluteString == "https://api.go2china.space/v1/voice/webrtc")
        #expect(ticket.ephemeralToken == "ephemeral-one-shot-ticket")
        #expect(ticket.remainingSeconds == 145)
        #expect(ticket.subprotocolHeaders == ["g2c.voice.v2", "ticket.ephemeral-one-shot-ticket"])
        #expect(LioCallLioSessionTicket.hasZeroQueryCredentials(try #require(ticket.wsURL)))
    }

    @Test func ticketRequestFailureNeverForges300sOfflineTicket() async throws {
        // 1. Missing bearer token -> throws .unauthenticated (NEVER returns 300s offline ticket!)
        let unauthClient = LioCallLioLiveTransportClient(
            baseEndpoint: URL(string: "https://api.go2china.space"),
            bearerProvider: { nil },
            session: Self.makeMockURLSession()
        )
        await #expect(throws: LioCallLioTransportError.unauthenticated) {
            _ = try await unauthClient.requestTicket(LioCallLioTicketRequest(language: .english, pickupMode: .handsFreeDuplex))
        }

        // 2. Missing endpoint -> throws .invalidEndpoint
        let noEndpointClient = LioCallLioLiveTransportClient(
            baseEndpoint: nil,
            bearerProvider: { "jwt-token" },
            session: Self.makeMockURLSession()
        )
        await #expect(throws: LioCallLioTransportError.invalidEndpoint) {
            _ = try await noEndpointClient.requestTicket(LioCallLioTicketRequest(language: .english, pickupMode: .handsFreeDuplex))
        }

        // 3. HTTP 401 / 402 / 503 -> throws exact error instead of faking 300s balance
        for (status, expected): (Int, LioCallLioTransportError) in [
            (401, .unauthenticated),
            (402, .insufficientBalance),
            (503, .serviceUnavailable),
        ] {
            MockTicketURLProtocol.handler = { req in
                let http = HTTPURLResponse(url: req.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: nil)!
                return (http, Data("{}".utf8))
            }
            let client = LioCallLioLiveTransportClient(
                baseEndpoint: URL(string: "https://api.go2china.space"),
                bearerProvider: { "jwt-token" },
                session: Self.makeMockURLSession()
            )
            await #expect(throws: expected) {
                _ = try await client.requestTicket(LioCallLioTicketRequest(language: .english, pickupMode: .handsFreeDuplex))
            }
        }
        MockTicketURLProtocol.handler = nil

        // 4. Query-string ticket in response fails closed as .nonCompliantTicket
        let leakyJSON = try JSONSerialization.data(withJSONObject: [
            "session_id": "vs_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "track": "qwen-audio-4-live",
            "provider_region": "dashscope_cn",
            "ws_url": "wss://api.go2china.space/api-ws/v1/live?ticket=leaked",
            "ws_subprotocol": "g2c.voice.v2",
            "ticket": "ephemeral",
            "remaining_seconds": 120,
        ])
        #expect(throws: LioCallLioTransportError.nonCompliantTicket) {
            _ = try LioCallLioLiveTransportClient.parseTicketResponseData(leakyJSON)
        }

        // 5. Missing remaining_seconds fails closed (NEVER defaults to 300s!)
        let missingBalanceJSON = try JSONSerialization.data(withJSONObject: [
            "session_id": "vs_cccccccccccccccccccccccccccccccc",
            "track": "qwen-audio-4-live",
            "provider_region": "dashscope_cn",
            "ws_url": "wss://api.go2china.space/api-ws/v1/live",
            "ticket": "ephemeral",
        ])
        #expect(throws: LioCallLioTransportError.invalidTicketResponse) {
            _ = try LioCallLioLiveTransportClient.parseTicketResponseData(missingBalanceJSON)
        }
    }

    @Test @MainActor func engineSurfacesRealFailureAndNeverClaimsConnectedOr300sBalanceOnTicketError() async {
        let transport = ControlledMediaTransport(ticketResult: .failure(LioCallLioTransportError.unauthenticated))
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 45),
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .chinese)

        #expect(engine.connectionState == .failed(.unauthenticated))
        #expect(!engine.hasConnectedMediaSession)
        #expect(engine.wallet.totalRemainingSeconds == 45)
        #expect(engine.track != .onDeviceOffline)
        #expect(!hardware.isSessionActive)
        #expect(engine.statusBannerMessage == LioCallLioMediaCopy.connectionFailedAuth.text(.chinese))
        #expect(engine.isSOSAvailable)

        // Advancing clock while failed must NEVER bill seconds
        await engine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 55.0)
        #expect(engine.elapsedSeconds == 0)
        #expect(engine.wallet.totalRemainingSeconds == 45)

        // Hanging up after failed setup emits ZERO fake 00:00 summary cards
        let summary = await engine.endCall(reason: .userHangup)
        #expect(summary == nil)
        #expect(engine.recentSummaries.isEmpty)
    }

    // MARK: - 2. RT-06 Strict Media-Ready ACK State Machine

    @Test @MainActor func mediaReadyACKRequiredBeforeConnectedBillingAndUplinkStreaming() async throws {
        let ticket = Self.makeValidCloudTicket(remainingSeconds: 180)
        let transport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: false)
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 180),
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)

        // Before server sends `media.ready`: MUST remain `.connecting`, 0s billed, hardware NOT active, uplink blocked!
        #expect(engine.connectionState == .connecting)
        #expect(!engine.hasConnectedMediaSession)
        #expect(!engine.canTransmitCloudUplinkAudio)
        #expect(!hardware.isSessionActive)

        await engine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 58.0)
        #expect(engine.elapsedSeconds == 0)
        #expect(engine.wallet.totalRemainingSeconds == 180)

        let oneChunkPCM = Data(repeating: 0x11, count: LioCallLioPCM16Codec.bytesPerChunk())
        hardware.simulateUplinkPCM16(oneChunkPCM)
        try await Task.sleep(for: .milliseconds(20))
        #expect(engine.uplinkChunksSentCount == 0)
        #expect((await transport.stats()).audioChunks == 0)

        // `session.ready` with `media_ready: false` MUST NOT promote to `.connected`!
        try await transport.emitServerJSON(["type": "session.ready", "media_ready": false], ticket: ticket)
        try await Task.sleep(for: .milliseconds(20))
        #expect(engine.connectionState == .connecting)
        #expect(!engine.hasConnectedMediaSession)

        // Explicit `media.ready` ACK transitions to `.connected`, activates hardware + AEC, and unlocks billing & uplink!
        try await transport.emitServerJSON(["type": "media.ready"], ticket: ticket)
        for _ in 0..<50 where !engine.connectionState.isConnected {
            try await Task.sleep(for: .milliseconds(10))
        }
        #expect(engine.connectionState == .connected)
        #expect(engine.hasConnectedMediaSession)
        #expect(hardware.isSessionActive)
        #expect(engine.isHardwareAECEnabled)
        #expect(engine.canTransmitCloudUplinkAudio)

        // Now billing ticks cleanly and uplink chunks stream!
        await engine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 58.0)
        #expect(engine.elapsedSeconds == 1)
        #expect(engine.wallet.totalRemainingSeconds == 179)

        hardware.simulateUplinkPCM16(oneChunkPCM)
        try await Task.sleep(for: .milliseconds(25))
        #expect(engine.uplinkChunksSentCount == 1)
        #expect((await transport.stats()).audioChunks == 1)

        _ = await engine.endCall(reason: .userHangup)
    }

    @Test func parseIncomingMediaReadyVariants() throws {
        let m1 = try JSONSerialization.data(withJSONObject: ["type": "media.ready", "session_id": "s1", "track": "qwen-audio-3.1-realtime-flash"])
        #expect(LioCallLioLiveTransportClient.parseIncomingJSON(m1) == .connected(track: .qwenAudio4Live, sessionID: "s1"))

        let m2 = try JSONSerialization.data(withJSONObject: ["type": "session.ready", "media_ready": true, "session_id": "s2"])
        #expect(LioCallLioLiveTransportClient.parseIncomingJSON(m2) == .connected(track: .qwenAudio4Live, sessionID: "s2"))

        let m3 = try JSONSerialization.data(withJSONObject: ["type": "session.ready", "media_ready": false])
        #expect(LioCallLioLiveTransportClient.parseIncomingJSON(m3) == nil)

        let m4 = try JSONSerialization.data(withJSONObject: ["type": "media.ready", "media_ready": false])
        #expect(LioCallLioLiveTransportClient.parseIncomingJSON(m4) == nil)
    }

    // MARK: - 3. Full-Duplex PCM16 Resampling, Uplink Gating, PTT Commit, Downlink Playback & <50ms Barge-In

    @Test func pcm16CodecResamples48kTo16kMonoLEAndChunksInto40msFrames() throws {
        // 120ms @ 48kHz = 5,760 Float32 samples -> 120ms @ 16kHz = 1,920 Int16 samples = 3,840 bytes = 3 x 40ms chunks (1,280 B each).
        let inputSamples = (0..<5760).map { i in Float(sin(2.0 * Double.pi * 440.0 * Double(i) / 48_000.0) * 0.5) }
        let pcm16 = LioCallLioPCM16Codec.resampleFloat32ToPCM16LE(
            samples: inputSamples,
            inputSampleRate: 48_000,
            outputSampleRate: 16_000
        )
        #expect(pcm16.count == 3_840)

        var chunker = LioCallLioUplinkPCM16Chunker(chunkDurationMs: 40)
        let chunks = chunker.append(pcm16)
        #expect(chunks.count == 3)
        #expect(chunks.allSatisfy { $0.count == 1_280 })
        #expect(chunker.bufferedBytes == 0)

        // Round-trip Base64 & PCM16 -> Float32 decode
        let b64 = LioCallLioPCM16Codec.encodeBase64(chunks[0])
        let decoded = try #require(LioCallLioPCM16Codec.decodeBase64(b64))
        #expect(decoded == chunks[0])
        let floats = LioCallLioPCM16Codec.decodePCM16LEToFloat32(decoded)
        #expect(floats.count == 640)
        #expect(floats.allSatisfy { $0 >= -1.0 && $0 <= 1.0 })
    }

    @Test @MainActor func uplinkGatingMuteStandbyPTTCommitAndLocalInterruptUnder50ms() async throws {
        let ticket = Self.makeValidCloudTicket(remainingSeconds: 600)
        let transport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: true)
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 600),
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)
        #expect(engine.connectionState == .connected)

        let chunk = Data(repeating: 0x22, count: LioCallLioPCM16Codec.bytesPerChunk())

        // 1. Muted -> MUST block uplink audio.append
        engine.toggleMute()
        #expect(!engine.canTransmitCloudUplinkAudio)
        hardware.simulateUplinkPCM16(chunk)
        try await Task.sleep(for: .milliseconds(20))
        #expect((await transport.stats()).audioChunks == 0)
        engine.toggleMute()

        // 2. Half-rate standby -> MUST block uplink audio.append
        await engine.handleTransportEvent(.standbyEntered(halfRate: true))
        #expect(!engine.canTransmitCloudUplinkAudio)
        hardware.simulateUplinkPCM16(chunk)
        try await Task.sleep(for: .milliseconds(20))
        #expect((await transport.stats()).audioChunks == 0)
        await engine.handleTransportEvent(.standbyResumed)

        // 3. Hold-to-Talk mode -> blocked while released, streams while pressed, sends audio.commit on release!
        engine.setPickupMode(.holdToTalk)
        #expect(!engine.canTransmitCloudUplinkAudio)
        hardware.simulateUplinkPCM16(chunk)
        try await Task.sleep(for: .milliseconds(20))
        #expect((await transport.stats()).audioChunks == 0)

        engine.setHoldToTalkPressed(true)
        #expect(engine.canTransmitCloudUplinkAudio)
        hardware.simulateUplinkPCM16(chunk)
        // Also add a partial remainder (400 bytes) that should flush on release before audio.commit
        hardware.simulateUplinkPCM16(Data(repeating: 0x33, count: 400))
        try await Task.sleep(for: .milliseconds(25))
        #expect((await transport.stats()).audioChunks == 1)

        engine.setHoldToTalkPressed(false)
        try await Task.sleep(for: .milliseconds(30))
        let afterPTT = await transport.stats()
        #expect(afterPTT.audioChunks == 2)
        #expect(afterPTT.commits == 1)
        #expect(afterPTT.controls.contains(.audioCommit))

        // 4. Downlink `audio.delta` + `audio.clear` + stale `response_id` crosstalk rejection + `< 50ms` barge-in!
        let downlinkPCM = Data(repeating: 0x44, count: 2_400)
        let downlinkB64 = LioCallLioPCM16Codec.encodeBase64(downlinkPCM)
        try await transport.emitServerJSON([
            "type": "audio.delta",
            "pcm16_b64": downlinkB64,
            "sample_rate": 24_000,
            "response_id": "resp_old_1",
        ], ticket: ticket)
        try await Task.sleep(for: .milliseconds(25))
        #expect(engine.downlinkChunksReceivedCount == 1)
        #expect(engine.avatarState == .speaking)
        #expect(hardware.acceptedDownlinkChunks.count == 1)
        #expect(hardware.acceptedDownlinkChunks[0].sampleRate == 24_000)

        // Server `audio.clear` cancels resp_old_1 in < 50ms
        try await transport.emitServerJSON([
            "type": "audio.clear",
            "response_id": "resp_old_1",
        ], ticket: ticket)
        try await Task.sleep(for: .milliseconds(25))
        #expect(hardware.interruptCount == 1)
        #expect(engine.lastInterruptClearLatencyMs < 50.0)
        #expect(hardware.downlinkQueue.queuedBytes == 0)

        // Late-arriving stale frame with cancelled `resp_old_1` MUST be rejected (zero crosstalk)!
        try await transport.emitServerJSON([
            "type": "audio.delta",
            "pcm16_b64": downlinkB64,
            "sample_rate": 24_000,
            "response_id": "resp_old_1",
        ], ticket: ticket)
        try await Task.sleep(for: .milliseconds(25))
        #expect(hardware.acceptedDownlinkChunks.count == 1)
        #expect(hardware.downlinkQueue.droppedStaleFramesCount == 1)

        // Fresh response `resp_new_2` plays cleanly, then local barge-in clears < 50ms & sends `audio.interrupt`!
        try await transport.emitServerJSON([
            "type": "audio.delta",
            "pcm16_b64": downlinkB64,
            "sample_rate": 24_000,
            "response_id": "resp_new_2",
        ], ticket: ticket)
        try await Task.sleep(for: .milliseconds(25))
        #expect(hardware.acceptedDownlinkChunks.count == 2)

        engine.interruptAssistantPlayback()
        try await Task.sleep(for: .milliseconds(25))
        #expect(engine.lastInterruptClearLatencyMs < 50.0)
        #expect((await transport.stats()).interrupts == 1)
        #expect((await transport.stats()).controls.contains(.audioInterrupt))
        #expect(hardware.downlinkQueue.isResponseCancelled("resp_new_2"))

        // 5. Zero double-speaking: captions arriving on Cloud Track 1 NEVER invoke AVSpeechSynthesizer!
        await engine.handleTransportEvent(.caption(speakerIsUser: false, text: "Palace Museum opens at 08:30.", isFinal: true))
        #expect(hardware.spokenOfflineCaptions.isEmpty)

        _ = await engine.endCall(reason: .userHangup)
    }

    @Test func downlinkQueueEnforcesBoundedBufferCap() {
        var queue = LioCallLioDownlinkAudioQueue(maxBufferedBytes: 8_192)
        #expect(queue.enqueue(byteCount: 4_096, responseID: "r1") == .accepted(generation: 0))
        #expect(queue.enqueue(byteCount: 4_096, responseID: "r1") == .accepted(generation: 0))
        #expect(queue.enqueue(byteCount: 2_048, responseID: "r1") == .droppedBufferFull)
        #expect(queue.droppedOverflowFramesCount == 1)

        queue.markPlayed(byteCount: 4_096, generation: 0)
        #expect(queue.enqueue(byteCount: 2_048, responseID: "r1") == .accepted(generation: 0))
    }

    @Test @MainActor func offlineTrack3CaptionStillAllowsLocalTTSWhileCloudTrackForbidsIt() async {
        let offlineTicket = LioCallLioLiveTransportClient.makeOfflineTrack3Ticket(remainingSeconds: 0)
        #expect(offlineTicket.remainingSeconds == 0)
        let transport = ControlledMediaTransport(ticketResult: .success(offlineTicket), autoEmitConnected: true)
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 60),
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)
        await engine.handleTransportEvent(.caption(speakerIsUser: false, text: "Offline survival tip ready.", isFinal: true))
        #expect(hardware.spokenOfflineCaptions == ["Offline survival tip ready."])

        _ = await engine.endCall(reason: .userHangup)
    }

    // MARK: - 4. RT-07 & RT-26: All 5 Backend Visual Cards + Safety Notices + Zero Silent Drops

    @Test @MainActor func parsesAllFiveBackendVisualCardClassesSafetyNoticesAndUnknownFallbackWithZeroDrops() async throws {
        // Exact shapes emitted by backend `call_lio_tools.py` (using `block_kind`, missing `id` on showcard, etc.)
        let payload: [String: Any] = [
            "type": "tool.result",
            "spoken_summary": "All five verified cards are ready.",
            "safety_notices": [
                "Always verify shared woks, oils, and sauces directly with restaurant staff.",
                "For medical emergencies in mainland China, dial 120.",
            ],
            "visual_blocks": [
                // 1. kb_source_card / kb_knowledge_card
                [
                    "block_kind": "kb_knowledge_card",
                    "entry_id": "kb_visa_240h",
                    "domain": "visa_transit",
                    "title": "240-Hour Visa-Free Transit",
                    "summary": "Eligible travelers can transit up to 240 hours across approved ports.",
                    "source_tier": "S1",
                    "official_url": "https://en.nia.gov.cn/",
                ],
                // 2. booking_rule_card (RT-26: not_required + open_on_public_holidays + official_only!)
                [
                    "block_kind": "booking_rule_card",
                    "rule_id": "shanghai.shanghai-museum-east",
                    "venue_name": "Shanghai Museum East",
                    "city": "shanghai",
                    "requirement": "not_required",
                    "closed_weekdays": ["tuesday"],
                    "open_on_public_holidays": true,
                    "official_channel_name": "Shanghai Museum Official",
                    "official_url": "https://ticket.dpm.org.cn/",
                    "official_only": true,
                    "recheck_required": false,
                ],
                // 3. place_info_card
                [
                    "block_kind": "place_info_card",
                    "place_id": "pl_bj_temple_of_heaven",
                    "city": "beijing",
                    "category": "attraction",
                    "title": "Temple of Heaven",
                    "name_zh": "天坛公园",
                    "name_en": "Temple of Heaven",
                    "address_zh": "北京市东城区天坛东里甲1号",
                    "address_en": "1 Tiantan East Rd, Dongcheng, Beijing",
                    "nearest_metro": "Line 5 Tiantan Dongmen",
                    "hours_zh": "06:00-22:00",
                    "intro": "Imperial altar complex in central Beijing.",
                    "official_url": "https://www.go2china.space/places/temple-of-heaven",
                    "official_only": false,
                ],
                // 4. showcard / allergy_safety_card (NO `id` field from backend!)
                [
                    "block_kind": "showcard",
                    "card_type": "allergy_safety",
                    "title": "我对花生严重过敏",
                    "zh_large_text": "您好，我对花生严重过敏，请勿加入花生或花生油。谢谢！",
                    "allergen_codes": ["allergy:peanut"],
                    "allergen_warning": "Always confirm shared woks and cooking oil with staff.",
                ],
                // 5. trip_draft_card (NO `summary`/`changes` from backend!)
                [
                    "block_kind": "trip_draft_card",
                    "draft_id": "draft_abcdef123456",
                    "action": "add_stop",
                    "day_index": 2,
                    "title": "Temple of Heaven",
                    "time_slot": "afternoon",
                    "notes": "Enter via East Gate",
                ],
                // 6. Future / unrecognized card kind -> MUST NOT be silently dropped by compactMap!
                [
                    "block_kind": "future_custom_advisory_v2",
                    "title": "Weather Advisory",
                    "summary": "Heavy rain expected in Hangzhou this afternoon.",
                ],
            ],
        ]

        let data = try JSONSerialization.data(withJSONObject: payload)
        let events = LioCallLioLiveTransportClient.parseIncomingEvents(data)
        #expect(events.count == 2)

        guard case let .toolCallCompleted(spoken, cards) = events[0] else {
            Issue.record("Expected toolCallCompleted as first event")
            return
        }
        #expect(spoken == "All five verified cards are ready.")
        // Zero drops: all 5 known classes + 1 fallback card = 6 cards!
        #expect(cards.count == 6)

        // 1. KB card
        if case let .officialKnowledge(id, title, _, _, url) = cards[0] {
            #expect(id == "kb_visa_240h")
            #expect(title == "240-Hour Visa-Free Transit")
            #expect(url?.absoluteString == "https://en.nia.gov.cn/")
        } else {
            Issue.record("Expected officialKnowledge card at index 0")
        }

        // 2. Booking rule card (RT-26: MUST say no advance booking required + open on public holidays, NEVER "requires advance booking"!)
        if case let .attractionTicket(id, venue, releaseWindow, officialNote, url) = cards[1] {
            #expect(id == "shanghai.shanghai-museum-east")
            #expect(venue == "Shanghai Museum East")
            #expect(releaseWindow.localizedCaseInsensitiveContains("No advance booking required"))
            #expect(!releaseWindow.localizedCaseInsensitiveContains("requires advance booking"))
            #expect(releaseWindow.localizedCaseInsensitiveContains("Open on public holidays"))
            #expect(officialNote.localizedCaseInsensitiveContains("Special exhibitions"))
            #expect(url?.absoluteString == "https://ticket.dpm.org.cn/")
        } else {
            Issue.record("Expected attractionTicket card at index 1")
        }

        // 3. Place info card
        if case let .placeInfo(id, placeID, title, nameZH, city, addressZH, _, metro, hours, _, url, _) = cards[2] {
            #expect(id == "pl_bj_temple_of_heaven")
            #expect(placeID == "pl_bj_temple_of_heaven")
            #expect(title == "Temple of Heaven")
            #expect(nameZH == "天坛公园")
            #expect(city == "beijing")
            #expect(addressZH == "北京市东城区天坛东里甲1号")
            #expect(metro == "Line 5 Tiantan Dongmen")
            #expect(hours == "06:00-22:00")
            #expect(url?.absoluteString == "https://www.go2china.space/places/temple-of-heaven")
        } else {
            Issue.record("Expected placeInfo card at index 2")
        }

        // 4. Allergy showcard (preserved despite missing `id` + carries caution warning!)
        if case let .showCard(id, category, zh, _, _, caution) = cards[3] {
            #expect(!id.isEmpty)
            #expect(category == .allergy)
            #expect(zh.contains("花生"))
            #expect(caution?.contains("shared woks") == true)
        } else {
            Issue.record("Expected allergy showCard at index 3")
        }

        // 5. Trip draft card (synthesizes summary/changes & strictly `.pendingConfirmation`)
        if case let .tripDraft(id, draftID, summary, changes, status) = cards[4] {
            #expect(id == "draft_abcdef123456")
            #expect(draftID == "draft_abcdef123456")
            #expect(summary.contains("Temple of Heaven"))
            #expect(!changes.isEmpty)
            #expect(status == .pendingConfirmation)
        } else {
            Issue.record("Expected tripDraft card at index 4")
        }

        // 6. Unrecognized card kind preserved as .safetyNotice (zero silent drop!)
        if case let .safetyNotice(_, title, notices) = cards[5] {
            #expect(title == "Weather Advisory")
            #expect(notices.contains("Heavy rain expected in Hangzhou this afternoon."))
        } else {
            Issue.record("Expected fallback safetyNotice card at index 5")
        }

        // Mandatory safety_notices event also emitted & ingested by engine!
        guard case let .safetyNotices(notices) = events[1] else {
            Issue.record("Expected safetyNotices as second event")
            return
        }
        #expect(notices.count == 2)

        let ticket = Self.makeValidCloudTicket()
        let transport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: true)
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300),
            transport: transport,
            audioHardware: LioCallLioNoopAudioHardwareController(),
            enableLiveTimer: false,
            registerWithCoordinator: false
        )
        await engine.startCall(language: .english)
        for event in events {
            await engine.handleTransportEvent(event)
        }
        #expect(engine.activeCards.count == 6)
        #expect(engine.activeSafetyNotices.count == 2)
        #expect(engine.stage == .cardDrawer)

        _ = await engine.endCall(reason: .userHangup)
    }

    @Test func bookingRuleCardStaleAndSafetyNoticesOnlyNeverDropped() throws {
        // Stale booking_rule_card MUST NOT show old window_days/release_time!
        let staleCard = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "booking_rule_card",
            "rule_id": "beijing.palace-museum",
            "venue_name": "Palace Museum",
            "requirement": "required",
            "window_days": 7,
            "release_time": "20:00",
            "recheck_required": true,
            "official_only": true,
        ]))
        if case let .attractionTicket(_, _, releaseWindow, _, _) = staleCard {
            #expect(!releaseWindow.contains("20:00"))
            #expect(!releaseWindow.contains("7 days"))
            #expect(releaseWindow.localizedCaseInsensitiveContains("official page"))
        } else {
            Issue.record("Expected attractionTicket")
        }

        // Also support explicit `allergy_safety_card` & `kb_source_card` aliases
        let allergyAlias = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "allergy_safety_card",
            "zh_large_text": "我对虾蟹贝类严重过敏。",
        ]))
        if case let .showCard(_, category, zh, _, _, _) = allergyAlias {
            #expect(category == .allergy)
            #expect(zh.contains("虾蟹贝类"))
        } else {
            Issue.record("Expected allergy showCard for allergy_safety_card alias")
        }

        let kbAlias = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "kb_source_card",
            "title": "Rail Ticket Policy",
            "summary": "Book official train tickets on 12306.",
            "official_url": "https://www.12306.cn/",
        ]))
        if case let .officialKnowledge(_, title, _, _, url) = kbAlias {
            #expect(title == "Rail Ticket Policy")
            #expect(url?.absoluteString == "https://www.12306.cn/")
        } else {
            Issue.record("Expected officialKnowledge for kb_source_card alias")
        }

        // Empty visual_blocks + non-empty safety_notices -> synthesizes safetyNotice card so user sees emergency notice!
        let safetyOnlyJSON = try JSONSerialization.data(withJSONObject: [
            "type": "tool.result",
            "spoken_summary": "For medical emergencies dial 120.",
            "visual_blocks": [],
            "safety_notices": ["Non-clinical guidance only. Dial 120 in mainland China."],
        ])
        let events = LioCallLioLiveTransportClient.parseIncomingEvents(safetyOnlyJSON)
        guard case let .toolCallCompleted(_, cards) = events.first else {
            Issue.record("Expected toolCallCompleted")
            return
        }
        #expect(cards.count == 1)
        if case let .safetyNotice(_, _, notices) = cards[0] {
            #expect(notices == ["Non-clinical guidance only. Dial 120 in mainland China."])
        } else {
            Issue.record("Expected synthesized safetyNotice card")
        }
    }

    // MARK: - 5. 8-Language Media Copy Parity & Zero Compliance Violations

    @Test func mediaCopyHasFullEightLanguageParityAndZeroForbiddenTerms() {
        #expect(LioCallLioMediaCopy.allEntries.count >= 14)
        for entry in LioCallLioMediaCopy.allEntries {
            for lang in LioLanguage.allCases {
                let text = entry.text(lang).trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!text.isEmpty, "Empty media copy for \(lang.wireCode)")
                #expect(!LioCallLioCompliance.containsForbiddenCopy(text), "Forbidden copy in \(lang.wireCode): \(text)")
            }
        }
        for reason in [
            LioCallLioConnectionFailureReason.unauthenticated,
            .invalidEndpoint,
            .insufficientBalance,
            .serviceUnavailable,
            .nonCompliantTicket,
            .mediaReadyTimeout,
            .networkFailed,
            .microphonePermissionDenied,
        ] {
            for lang in LioLanguage.allCases {
                let msg = LioCallLioMediaCopy.failureMessage(reason, language: lang)
                #expect(!msg.isEmpty)
                #expect(!LioCallLioCompliance.containsForbiddenCopy(msg))
            }
        }
    }
}
