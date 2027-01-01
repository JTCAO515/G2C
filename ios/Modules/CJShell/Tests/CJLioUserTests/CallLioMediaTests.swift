import Darwin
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
        var audioSendDelayMs: UInt64 = 0
        var sentControls: [LioCallLioControlSignal] = []
        var sentAudioChunks: [Data] = []
        var sentTimeline: [String] = []
        var commitCount: Int = 0
        var interruptCount: Int = 0
        var disconnectReasons: [LioCallLioEndReason] = []
        private var continuation: AsyncStream<LioCallLioTransportEvent>.Continuation?

        init(
            ticketResult: Result<LioCallLioSessionTicket, Error>,
            autoEmitConnected: Bool = false,
            audioSendDelayMs: UInt64 = 0
        ) {
            self.ticketResult = ticketResult
            self.autoEmitConnected = autoEmitConnected
            self.audioSendDelayMs = audioSendDelayMs
        }

        func setTicketResult(_ next: Result<LioCallLioSessionTicket, Error>) {
            ticketResult = next
        }

        func setAutoEmitConnected(_ enabled: Bool) {
            autoEmitConnected = enabled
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

        func emitServerJSON(_ object: [String: Any], ticket: LioCallLioSessionTicket, language: LioLanguage = .english) throws {
            let data = try JSONSerialization.data(withJSONObject: object)
            let events = LioCallLioLiveTransportClient.parseIncomingEvents(
                data,
                defaultTrack: ticket.track,
                defaultSessionID: ticket.sessionID,
                language: language
            )
            for event in events {
                continuation?.yield(event)
            }
        }

        func sendControl(_ signal: LioCallLioControlSignal) async {
            sentControls.append(signal)
        }

        func sendAudioPCM16(_ pcm16Data: Data) async {
            if audioSendDelayMs > 0 {
                try? await Task.sleep(for: .milliseconds(Int(audioSendDelayMs)))
            }
            sentAudioChunks.append(pcm16Data)
            sentTimeline.append("append:\(pcm16Data.count)")
            sentControls.append(.audioAppend(pcm16Base64: LioCallLioPCM16Codec.encodeBase64(pcm16Data)))
        }

        func commitAudio() async {
            commitCount += 1
            sentTimeline.append("commit")
            sentControls.append(.audioCommit)
        }

        func interruptAudio() async {
            interruptCount += 1
            sentTimeline.append("interrupt")
            sentControls.append(.audioInterrupt)
        }

        func disconnect(reason: LioCallLioEndReason) async {
            disconnectReasons.append(reason)
            continuation?.finish()
            continuation = nil
        }

        func stats() -> (
            audioChunks: Int,
            commits: Int,
            interrupts: Int,
            controls: [LioCallLioControlSignal],
            timeline: [String],
            disconnects: [LioCallLioEndReason]
        ) {
            (sentAudioChunks.count, commitCount, interruptCount, sentControls, sentTimeline, disconnectReasons)
        }
    }

    private actor SpyLiveActivityRuntime: LioCallLioLiveActivityRuntime {
        var starts: Int = 0
        var ends: Int = 0

        func start(snapshot: LioCallLioLiveActivitySnapshot) async -> Bool {
            starts += 1
            return true
        }
        func update(snapshot: LioCallLioLiveActivitySnapshot) async {}
        func end() async { ends += 1 }
        func counts() -> (starts: Int, ends: Int) { (starts, ends) }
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

    // MARK: - 6. Review Regressions (P0-1, P0-2, P1-1..P1-4, P2-1..P2-3)

    @Test @MainActor func p0_1_deniedMicrophoneAndAudioEngineFailureNeverConnectOrBill() async throws {
        // 1. Denied microphone permission fails BEFORE requesting ticket, 0s billed, SOS still open!
        let ticket = Self.makeValidCloudTicket(remainingSeconds: 120)
        let deniedHardware = LioCallLioNoopAudioHardwareController()
        deniedHardware.simulatedMicrophonePermissionGranted = false
        let deniedTransport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: true)
        let deniedEngine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 120),
            transport: deniedTransport,
            audioHardware: deniedHardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await deniedEngine.startCall(language: .chinese)
        #expect(deniedHardware.permissionRequestCount == 1)
        #expect(deniedEngine.connectionState == .failed(.microphonePermissionDenied))
        #expect(!deniedEngine.hasConnectedMediaSession)
        #expect(!deniedHardware.isSessionActive)
        #expect(deniedEngine.statusBannerMessage == LioCallLioMediaCopy.connectionFailedMicrophone.text(.chinese))
        #expect(deniedEngine.isSOSAvailable)

        await deniedEngine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 55.0)
        #expect(deniedEngine.elapsedSeconds == 0)
        #expect(deniedEngine.wallet.totalRemainingSeconds == 120)
        #expect(await deniedEngine.endCall(reason: .userHangup) == nil)

        // 2. AVAudioEngine start failure MUST fail closed (never stay `.connected`, disconnects transport & ends Live Activity)!
        let brokenHardware = LioCallLioNoopAudioHardwareController()
        brokenHardware.simulatedAudioEngineStartSucceeds = false
        let brokenTransport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: true)
        let spyLA = SpyLiveActivityRuntime()
        let brokenEngine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 120),
            transport: brokenTransport,
            audioHardware: brokenHardware,
            liveActivity: LioCallLioLiveActivityController(runtime: spyLA, isFeatureEnabled: { true }),
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await brokenEngine.startCall(language: .english)
        try await Task.sleep(for: .milliseconds(25))
        #expect(brokenEngine.connectionState == .failed(.networkFailed))
        #expect(!brokenEngine.hasConnectedMediaSession)
        #expect(!brokenHardware.isSessionActive)
        #expect(!(await brokenTransport.stats()).disconnects.isEmpty)
        #expect((await spyLA.counts()).ends >= 1)

        await brokenEngine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 55.0)
        #expect(brokenEngine.elapsedSeconds == 0)
        #expect(brokenEngine.wallet.totalRemainingSeconds == 120)
    }

    @Test @MainActor func p0_2_mutedHardwareGateZeroLeakAndStrictSerialFIFOUplinkBeforeCommit() async throws {
        let ticket = Self.makeValidCloudTicket(remainingSeconds: 300)
        // Deliberate async send delay on audio chunks to prove serial FIFO prevents `audio.commit` from racing ahead!
        let transport = ControlledMediaTransport(
            ticketResult: .success(ticket),
            autoEmitConnected: true,
            audioSendDelayMs: 12
        )
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300),
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)
        #expect(hardware.isUplinkCaptureEnabled == true)

        // 1. Mute closes hardware capture gate and clears any partial buffered bytes -> ZERO muted leak on unmute!
        hardware.simulateUplinkPCM16(Data(repeating: 0xAA, count: 600)) // partial < 1280
        #expect(hardware.uplinkBufferedBytes == 600)
        engine.toggleMute()
        #expect(hardware.isUplinkCaptureEnabled == false)
        #expect(hardware.uplinkBufferedBytes == 0)

        // Feeding audio while muted MUST drop at hardware gate with 0 bytes buffered!
        hardware.simulateUplinkPCM16(Data(repeating: 0xBB, count: 1_280))
        hardware.simulateUplinkPCM16(Data(repeating: 0xCC, count: 500))
        #expect(hardware.uplinkBufferedBytes == 0)
        #expect(engine.uplinkChunksSentCount == 0)
        engine.toggleMute()

        // 2. Switch to PTT: pressing opens gate, releasing drains remainder and sends `append -> append -> commit` strictly in FIFO order!
        engine.setPickupMode(.holdToTalk)
        #expect(hardware.isUplinkCaptureEnabled == false)
        hardware.simulateUplinkPCM16(Data(repeating: 0xDD, count: 900))
        #expect(hardware.uplinkBufferedBytes == 0)

        engine.setHoldToTalkPressed(true)
        #expect(hardware.isUplinkCaptureEnabled == true)
        hardware.simulateUplinkPCM16(Data(repeating: 0x01, count: 1_280))
        hardware.simulateUplinkPCM16(Data(repeating: 0x02, count: 1_280))
        hardware.simulateUplinkPCM16(Data(repeating: 0x03, count: 440))
        engine.setHoldToTalkPressed(false)
        #expect(hardware.isUplinkCaptureEnabled == false)
        #expect(hardware.uplinkBufferedBytes == 0)

        for _ in 0..<50 {
            if (await transport.stats()).commits >= 1 { break }
            try await Task.sleep(for: .milliseconds(10))
        }
        let stats = await transport.stats()
        #expect(stats.timeline == ["append:1280", "append:1280", "append:440", "commit"])

        _ = await engine.endCall(reason: .userHangup)
    }

    @Test @MainActor func p1_1_insufficientBalanceZerosWalletAndRetrySyncsServerRemainingSeconds() async throws {
        // 1. Default wallet (300s) receiving 402 / insufficientBalance MUST zero to 00:00 (never leave 05:00!)
        let transport = ControlledMediaTransport(
            ticketResult: .failure(LioCallLioTransportError.insufficientBalance),
            autoEmitConnected: true
        )
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)
        #expect(engine.connectionState == .failed(.insufficientBalance))
        #expect(engine.billingState == .exhausted)
        #expect(engine.wallet.totalRemainingSeconds == 0)
        #expect(engine.formattedRemainingMinutes == "00:00")

        // 2. Retrying after server tops up syncs the REAL server `remaining_seconds` (145s, not stale 300s!)
        await transport.setTicketResult(.success(Self.makeValidCloudTicket(remainingSeconds: 145)))
        await engine.retryConnection()
        #expect(engine.connectionState == .connected)
        #expect(engine.wallet.totalRemainingSeconds == 145)
        #expect(engine.formattedRemainingMinutes == "02:25")

        _ = await engine.endCall(reason: .userHangup)
    }

    @Test @MainActor func p1_2_handsFreeDebouncedBargeInImmediateStandbyWakeAndAnonymousDownlinkIsolation() async throws {
        let ticket = Self.makeValidCloudTicket(remainingSeconds: 300)
        let transport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: true)
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300),
            transport: transport,
            audioHardware: hardware,
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)

        // 1. Immediate standby wake on hands-free speech (zero 1s timer lag!)
        await engine.handleTransportEvent(.standbyEntered(halfRate: true))
        #expect(engine.billingState == .halfRateStandby)
        #expect(hardware.isUplinkCaptureEnabled == false)
        hardware.simulateLiveAudioMetrics(isSpeechDetected: true, ambientDBSPL: 60.0)
        #expect(engine.billingState == .active)
        #expect(!engine.showsStandbyBanner)
        #expect(hardware.isUplinkCaptureEnabled == true)

        // 2. Play anonymous (`response_id == nil`) downlink audio -> Lio is speaking
        let audioBytes = Data(repeating: 0x55, count: 1_920)
        let b64 = LioCallLioPCM16Codec.encodeBase64(audioBytes)
        try await transport.emitServerJSON(["type": "audio.delta", "pcm16_b64": b64, "sample_rate": 24_000], ticket: ticket)
        try await Task.sleep(for: .milliseconds(20))
        #expect(engine.avatarState == .speaking)
        #expect(hardware.acceptedDownlinkChunks.count == 1)

        // Soft ambient speech (60 dB) or 2 high spikes MUST NOT interrupt Lio (debounce + SNR protection!)
        hardware.simulateLiveAudioMetrics(isSpeechDetected: true, ambientDBSPL: 60.0)
        hardware.simulateLiveAudioMetrics(isSpeechDetected: true, ambientDBSPL: 74.0)
        hardware.simulateLiveAudioMetrics(isSpeechDetected: true, ambientDBSPL: 75.0)
        #expect(engine.avatarState == .speaking)
        #expect(hardware.interruptCount == 0)

        // 3rd consecutive high-SNR near-field speech frame triggers clean barge-in!
        hardware.simulateLiveAudioMetrics(isSpeechDetected: true, ambientDBSPL: 76.0)
        try await Task.sleep(for: .milliseconds(25))
        #expect(engine.avatarState == .listening)
        #expect(hardware.interruptCount == 1)
        #expect((await transport.stats()).interrupts == 1)

        // Late anonymous (`response_id == nil`) stale chunk MUST be dropped after local barge-in!
        try await transport.emitServerJSON(["type": "audio.delta", "pcm16_b64": b64, "sample_rate": 24_000], ticket: ticket)
        try await Task.sleep(for: .milliseconds(20))
        #expect(hardware.acceptedDownlinkChunks.count == 1)
        #expect(hardware.downlinkQueue.droppedStaleFramesCount == 1)

        // Once server signals next turn (`avatar.state == .speaking` or `audio.clear`), anonymous audio plays again!
        await engine.handleTransportEvent(.avatarStateChanged(.speaking))
        try await transport.emitServerJSON(["type": "audio.delta", "pcm16_b64": b64, "sample_rate": 24_000], ticket: ticket)
        try await Task.sleep(for: .milliseconds(20))
        #expect(hardware.acceptedDownlinkChunks.count == 2)

        _ = await engine.endCall(reason: .userHangup)
    }

    @Test func p1_3_eightLanguageBookingAndTripDraftLocalizationAndRecheckOverridesReleaseWindow() throws {
        // 1. `zh` booking_rule_card with `not_required`, Tuesday closure, public holidays open -> ZERO English weekdays!
        let zhBooking = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "booking_rule_card",
            "rule_id": "shanghai.shanghai-museum-east",
            "venue_name": "上海博物馆东馆",
            "requirement": "not_required",
            "closed_weekdays": ["tuesday"],
            "open_on_public_holidays": true,
            "official_only": true,
            "recheck_required": false,
        ], language: .chinese))
        if case let .attractionTicket(_, _, releaseWindow, officialNote, _) = zhBooking {
            #expect(releaseWindow.contains("常规入馆免预约"))
            #expect(releaseWindow.contains("周二"))
            #expect(!releaseWindow.localizedCaseInsensitiveContains("tuesday"))
            #expect(releaseWindow.contains("法定节假日照常开放"))
            #expect(officialNote.contains("特展项目仅支持官方渠道预约"))
        } else {
            Issue.record("Expected attractionTicket for zh")
        }

        // 2. `fr` booking_rule_card & trip_draft_card localized in French!
        let frBooking = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "booking_rule_card",
            "rule_id": "beijing.palace-museum",
            "venue_name": "Cité interdite",
            "requirement": "required",
            "window_days": 7,
            "release_time": "20:00",
            "closed_weekdays": ["monday"],
            "open_on_public_holidays": true,
            "official_only": true,
        ], language: .french))
        if case let .attractionTicket(_, _, releaseWindow, officialNote, _) = frBooking {
            #expect(releaseWindow.contains("7 jours"))
            #expect(releaseWindow.contains("lundi"))
            #expect(!releaseWindow.localizedCaseInsensitiveContains("monday"))
            #expect(releaseWindow.contains("jours fériés"))
            #expect(officialNote.contains("Réservation officielle"))
        } else {
            Issue.record("Expected attractionTicket for fr")
        }

        let frDraft = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "trip_draft_card",
            "draft_id": "draft_fr_1",
            "action": "add_stop",
            "day_index": 3,
            "title": "Temple du Ciel",
            "time_slot": "afternoon",
        ], language: .french))
        if case let .tripDraft(_, _, summary, changes, _) = frDraft {
            #expect(summary.contains("Jour 3"))
            #expect(summary.contains("Après-midi"))
            #expect(changes.first?.contains("Ajouter une étape") == true)
        } else {
            Issue.record("Expected tripDraft for fr")
        }

        // 3. `recheck_required: true` MUST override an explicit stale `release_window` string!
        let staleOverride = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "booking_rule_card",
            "rule_id": "beijing.palace-museum",
            "venue_name": "故宫博物院",
            "release_window": "Opens 7 days ahead at 20:00",
            "recheck_required": true,
        ], language: .chinese))
        if case let .attractionTicket(_, _, releaseWindow, _, _) = staleOverride {
            #expect(!releaseWindow.contains("20:00"))
            #expect(releaseWindow == LioCallLioMediaCopy.bookingCheckOfficialLatest.text(.chinese))
        } else {
            Issue.record("Expected stale attractionTicket")
        }
    }

    @Test func p2_1_and_p2_2_subprotocolTokenValidationAndCrossTurnShowCardIDs() throws {
        // P2-1: Reject illegal HTTP token characters in Sec-WebSocket-Protocol (`ticket` / `wsSubprotocol`).
        for badToken in ["bad token", "bad\r\ntoken", "bad,token", "bad=token", "bad\"token", "令牌"] {
            #expect(!LioCallLioSessionTicket.isValidWebSocketSubprotocolToken(badToken))
            let ticket = LioCallLioSessionTicket(
                sessionID: "vs_1",
                track: .qwenAudio4Live,
                providerRegion: "dashscope_cn",
                wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live"),
                ephemeralToken: badToken,
                remainingSeconds: 60
            )
            #expect(!ticket.isCompliantAndSafe)
        }
        #expect(LioCallLioSessionTicket.isValidWebSocketSubprotocolToken("tkt_valid-token.123"))

        // P2-2: Two consecutive showcards without `id` MUST receive distinct content-hashed IDs and avoid repeating Chinese title!
        let taxiCard = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "showcard",
            "card_type": "taxi_driver",
            "title": "您好，请送我去「天坛公园」",
            "zh_large_text": "您好，请送我去「天坛公园」。谢谢！",
        ], index: 0))
        let phraseCard = try #require(LioCallLioLiveTransportClient.parseVisualCard([
            "block_kind": "showcard",
            "card_type": "taxi_driver",
            "title": "您好，请送我去「颐和园」",
            "zh_large_text": "您好，请送我去「颐和园」。谢谢！",
        ], index: 0))
        #expect(taxiCard.id != phraseCard.id)
        if case let .showCard(_, _, _, _, meaning, _) = taxiCard {
            #expect(meaning.isEmpty)
        } else {
            Issue.record("Expected showCard")
        }
    }

    @Test func p2_3_realMediaReadyWatchdogTimesOutWithoutConnected() async throws {
        // Bind a real loopback TCP listener that accepts & holds the socket silent without sending `media.ready`
        // so the real `mediaReadyTimeout` watchdog deterministically fires `.connectionFailed(.mediaReadyTimeout)`!
        let listenFD = socket(AF_INET, SOCK_STREAM, 0)
        #expect(listenFD >= 0)
        defer { close(listenFD) }
        var yes: Int32 = 1
        setsockopt(listenFD, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))
        let bindRes = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(listenFD, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        #expect(bindRes == 0)
        #expect(listen(listenFD, 4) == 0)

        var boundAddr = sockaddr_in()
        var addrLen = socklen_t(MemoryLayout<sockaddr_in>.size)
        _ = withUnsafeMutablePointer(to: &boundAddr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                getsockname(listenFD, $0, &addrLen)
            }
        }
        let port = Int(UInt16(bigEndian: boundAddr.sin_port))
        #expect(port > 0)

        let acceptedBox = LockedFD()
        let acceptQueue = DispatchQueue(label: "calllio.test.watchdog.accept")
        acceptQueue.async {
            let clientFD = accept(listenFD, nil, nil)
            if clientFD >= 0 {
                acceptedBox.set(clientFD)
            }
        }
        defer { acceptedBox.closeIfOpen() }

        let client = LioCallLioLiveTransportClient(
            baseEndpoint: URL(string: "http://127.0.0.1:\(port)"),
            bearerProvider: { "tok" },
            session: URLSession(configuration: .ephemeral),
            mediaReadyTimeoutSeconds: 0.12
        )
        let ticket = LioCallLioSessionTicket(
            sessionID: "vs_timeout_test",
            track: .qwenAudio4Live,
            providerRegion: "dashscope_cn",
            wsURL: URL(string: "ws://127.0.0.1:\(port)/api-ws/v1/live"),
            ephemeralToken: "tkt_watchdog_01",
            remainingSeconds: 60
        )
        let stream = try await client.connect(ticket: ticket)
        var events: [LioCallLioTransportEvent] = []
        for await event in stream {
            events.append(event)
        }
        #expect(!events.contains(where: { if case .connected = $0 { return true }; return false }))
        #expect(events == [.connectionFailed(.mediaReadyTimeout)])
    }

    private final class LockedFD: @unchecked Sendable {
        private let lock = NSLock()
        private var fd: Int32 = -1
        func set(_ newFD: Int32) {
            lock.lock()
            fd = newFD
            lock.unlock()
        }
        func closeIfOpen() {
            lock.lock()
            let cur = fd
            fd = -1
            lock.unlock()
            if cur >= 0 { close(cur) }
        }
    }

    @Test @MainActor func p1_4_sessionErrorClosesTransportAndEndsLiveActivity() async throws {
        let ticket = Self.makeValidCloudTicket(remainingSeconds: 300)
        let transport = ControlledMediaTransport(ticketResult: .success(ticket), autoEmitConnected: false)
        let hardware = LioCallLioNoopAudioHardwareController()
        let spyLA = SpyLiveActivityRuntime()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300),
            transport: transport,
            audioHardware: hardware,
            liveActivity: LioCallLioLiveActivityController(runtime: spyLA, isFeatureEnabled: { true }),
            enableLiveTimer: false,
            registerWithCoordinator: false
        )

        await engine.startCall(language: .english)
        try await transport.emitServerJSON(["type": "session.error", "code": "service_unavailable"], ticket: ticket)
        for _ in 0..<50 {
            if engine.connectionState == .failed(.serviceUnavailable) { break }
            try await Task.sleep(for: .milliseconds(10))
        }
        try await Task.sleep(for: .milliseconds(25))
        #expect(engine.connectionState == .failed(.serviceUnavailable))
        #expect(!(await transport.stats()).disconnects.isEmpty)
        #expect((await spyLA.counts()).ends >= 1)
    }
}
