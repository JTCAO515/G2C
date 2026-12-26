import CryptoKit
import Foundation

// MARK: - Monotonic Clock & `T_useful` Metrics (spec §5, Cases #24/#25)

/// Monotonic millisecond clock backed by Swift `ContinuousClock` (mach_continuous_time on Apple platforms).
public protocol LioV4MonotonicClock: Sendable {
    func nowMilliseconds() -> Double
}

public struct LioV4ContinuousMonotonicClock: LioV4MonotonicClock, Sendable {
    private let origin: ContinuousClock.Instant

    public init(origin: ContinuousClock.Instant = ContinuousClock.now) {
        self.origin = origin
    }

    public func nowMilliseconds() -> Double {
        let duration = origin.duration(to: ContinuousClock.now)
        let (seconds, attoseconds) = duration.components
        return Double(seconds) * 1_000.0 + Double(attoseconds) / 1_000_000_000_000_000.0
    }
}

/// Client-side monotonic latency tracker strictly distinguishing `T_useful`, `T_text`, `T_complete`, and `T_save`.
///
/// IRON RULES (spec §5 & Case #24):
/// - `status` events, skeletons, clarification/help prompts, tombstones, empty text blocks,
///   unverified blocks (`verified == false` / `provenance_complete == false`), and `UNKNOWN`
///   receipts NEVER set `tUsefulMs`, `tTextMs`, or `tSaveMs`.
public struct LioV4TurnMetrics: Equatable, Sendable {
    public let sentMonoMs: Double
    public private(set) var tUsefulMs: Double?
    public private(set) var tTextMs: Double?
    public private(set) var tCompleteMs: Double?
    public private(set) var tSaveMs: Double?
    public private(set) var statusEventsCount: Int = 0
    public private(set) var verifiedBlockCount: Int = 0
    public private(set) var tombstoneCount: Int = 0
    public private(set) var redactedReceiptCount: Int = 0
    public private(set) var firstUsefulSeq: Int?

    public var hasUsefulOutput: Bool {
        tUsefulMs != nil
    }

    public init(sentMonoMs: Double) {
        self.sentMonoMs = sentMonoMs
    }

    public mutating func recordAppliedEvent(_ event: LioV4TurnWireEvent, atMonoMs nowMonoMs: Double) {
        let elapsed = max(0.0, nowMonoMs - sentMonoMs)

        if event.tombstone {
            tombstoneCount += 1
            return
        }

        switch event.eventType {
        case .status:
            statusEventsCount += 1
            return

        case .end, .stop:
            if tCompleteMs == nil {
                tCompleteMs = elapsed
            }
            return

        case .verifiedBlock, .proposal:
            guard Self.isGenuinelyUsefulContentEvent(event) else { return }
            if event.eventType == .verifiedBlock {
                verifiedBlockCount += 1
            }
            if tUsefulMs == nil {
                tUsefulMs = elapsed
                firstUsefulSeq = event.seq
            }
            if tTextMs == nil {
                tTextMs = elapsed
            }

        case .receipt:
            if event.redacted {
                redactedReceiptCount += 1
            }
            guard Self.isAuthoritativeSavedReceipt(event) else { return }
            if tSaveMs == nil {
                tSaveMs = elapsed
            }
            if tUsefulMs == nil {
                tUsefulMs = elapsed
                firstUsefulSeq = event.seq
            }
        }
    }

    /// Returns true ONLY when an event carries verified, non-skeleton, non-clarification, non-help, non-empty content.
    public static func isGenuinelyUsefulContentEvent(_ event: LioV4TurnWireEvent) -> Bool {
        guard !event.tombstone,
              event.eventType == .verifiedBlock || event.eventType == .proposal,
              let payload = event.payload,
              !payload.isEmpty else {
            return false
        }
        if payload["skeleton"]?.boolValue == true { return false }
        if payload["verified"]?.boolValue == false { return false }
        if payload["provenance_complete"]?.boolValue == false { return false }
        if let kind = payload["kind"]?.stringValue?.lowercased(),
           ["status", "skeleton", "clarify", "clarification", "help", "emergency", "thinking"].contains(kind) {
            return false
        }
        // P1-5: Reject empty/whitespace-only or null `text`/`content` regardless of extra metadata keys
        // (e.g. `{"block_id": "b1", "verified": true, "text": "   "}` MUST NOT pollute `T_useful` / `T_text`).
        if let textVal = payload["text"] {
            switch textVal {
            case .null:
                return false
            case .string(let text) where text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty:
                return false
            default:
                break
            }
        }
        if let contentVal = payload["content"] {
            switch contentVal {
            case .null:
                return false
            case .string(let content) where content.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty:
                return false
            default:
                break
            }
        }
        return true
    }

    public static func isAuthoritativeSavedReceipt(_ event: LioV4TurnWireEvent) -> Bool {
        guard !event.tombstone,
              event.eventType == .receipt,
              let payload = event.payload else {
            return false
        }
        guard let outcome = payload["outcome"]?.stringValue?.uppercased() else {
            return false
        }
        // Strictly reject UNKNOWN or NOT_SAVED from polluting T_save / T_useful.
        return outcome == "SAVED"
    }
}

// MARK: - Continuous-Cursor Stream Reconciler (Cases #16/#25/#28 & Cross-Platform Hardening)

public struct LioV4CursorIngestResult: Equatable, Sendable {
    public let newlyApplied: [LioV4TurnWireEvent]
    public let overwrittenEvents: [LioV4TurnWireEvent]
    public let wasDuplicate: Bool
    public let wasBufferedOutOfOrder: Bool

    public init(
        newlyApplied: [LioV4TurnWireEvent] = [],
        overwrittenEvents: [LioV4TurnWireEvent] = [],
        wasDuplicate: Bool = false,
        wasBufferedOutOfOrder: Bool = false
    ) {
        self.newlyApplied = newlyApplied
        self.overwrittenEvents = overwrittenEvents
        self.wasDuplicate = wasDuplicate
        self.wasBufferedOutOfOrder = wasBufferedOutOfOrder
    }
}

public struct LioV4SnapshotReconcileResult: Equatable, Sendable {
    public let reconciledPreWindowEvents: [LioV4TurnWireEvent]
    /// Events already applied whose contents were overwritten (e.g. tombstoned/redacted) by the snapshot.
    public let snapshotOverwrittenEvents: [LioV4TurnWireEvent]
    /// Brand-new sequence events added by the snapshot (never previously applied).
    public let snapshotNewlyAppliedEvents: [LioV4TurnWireEvent]
    public let preWindowFailClosedTriggered: Bool

    public var snapshotAppliedOrUpdated: [LioV4TurnWireEvent] {
        snapshotOverwrittenEvents + snapshotNewlyAppliedEvents
    }

    public init(
        reconciledPreWindowEvents: [LioV4TurnWireEvent],
        snapshotOverwrittenEvents: [LioV4TurnWireEvent],
        snapshotNewlyAppliedEvents: [LioV4TurnWireEvent],
        preWindowFailClosedTriggered: Bool
    ) {
        self.reconciledPreWindowEvents = reconciledPreWindowEvents
        self.snapshotOverwrittenEvents = snapshotOverwrittenEvents
        self.snapshotNewlyAppliedEvents = snapshotNewlyAppliedEvents
        self.preWindowFailClosedTriggered = preWindowFailClosedTriggered
    }
}

/// Strict ordered SSE v2 cursor reconciler implementing every Build 109 hardening rule:
/// 1. Explicitly preserves `lastKnownMemoryEpoch: Int?` from turn creation (`nil` distinct from `0`).
/// 2. `prepareForReconnect()` clears out-of-order `_buffered` events before reconnecting.
/// 3. `ingest()` ALWAYS applies `tombstone: true` or `redacted: true` in-place even when
///    `seq <= lastAppliedSeq` or already buffered (never drops server revocations as duplicates!).
/// 4. `applyAuthorizedSnapshot()` on `410 Gone` clears `_buffered`, checks `minSnapSeq > 1` with
///    `lastKnownMemoryEpoch == nil || snap.memoryEpoch != lastKnownMemoryEpoch` to fail-closed tombstone
///    all pre-window non-receipt events and redact pre-window `receipt` display fields while keeping `SAVED`.
public struct LioV4CursorReconciler: Equatable, Sendable {
    public let turnId: String
    public private(set) var lastKnownMemoryEpoch: Int?
    public private(set) var lastAppliedSeq: Int = 0
    public private(set) var appliedEvents: [LioV4TurnWireEvent] = []
    private var appliedIndexBySeq: [Int: Int] = [:]
    private var buffered: [Int: LioV4TurnWireEvent] = [:]
    public private(set) var terminalReached: Bool = false
    public private(set) var duplicateCount: Int = 0
    public private(set) var outOfOrderCount: Int = 0
    public private(set) var revocationOverwriteCount: Int = 0

    public init(turnId: String, initialMemoryEpoch: Int?) {
        self.turnId = turnId
        self.lastKnownMemoryEpoch = initialMemoryEpoch
    }

    public var resumeAfterSeq: Int {
        lastAppliedSeq
    }

    public var resumeLastEventIdHeader: String? {
        lastAppliedSeq > 0 ? "seq:\(lastAppliedSeq)" : nil
    }

    public var pendingBufferedSeqs: [Int] {
        buffered.keys.sorted()
    }

    /// MUST be called before every SSE reconnect attempt to prevent stale pre-disconnect
    /// out-of-order frames from leaking across re-authorization boundaries.
    public mutating func prepareForReconnect() {
        buffered.removeAll()
    }

    public mutating func ingest(_ event: LioV4TurnWireEvent) -> LioV4CursorIngestResult {
        guard event.turnId == turnId else {
            return LioV4CursorIngestResult()
        }

        // Cross-platform pitfall #2 + P1-5:
        // - Already applied (`appliedIndexBySeq`): overwrite in-place AND emit via `overwrittenEvents` immediately!
        // - Already buffered (`buffered`): overwrite in-place WITHOUT emitting early out-of-order so it is
        //   delivered strictly once when the sequence gap closes (zero out-of-order double-delivery!).
        if event.tombstone || event.redacted {
            if let existingIdx = appliedIndexBySeq[event.seq] {
                appliedEvents[existingIdx] = event
                revocationOverwriteCount += 1
                if event.eventType.isTerminal {
                    terminalReached = true
                }
                return LioV4CursorIngestResult(overwrittenEvents: [event])
            }
            if buffered[event.seq] != nil {
                buffered[event.seq] = event
                revocationOverwriteCount += 1
                return LioV4CursorIngestResult(wasBufferedOutOfOrder: true)
            }
        }

        if event.seq <= lastAppliedSeq || buffered[event.seq] != nil {
            duplicateCount += 1
            return LioV4CursorIngestResult(wasDuplicate: true)
        }

        if event.seq > lastAppliedSeq + 1 {
            outOfOrderCount += 1
            buffered[event.seq] = event
            return LioV4CursorIngestResult(wasBufferedOutOfOrder: true)
        }

        // Contiguous next event (`event.seq == lastAppliedSeq + 1`): drain all contiguous buffered events.
        buffered[event.seq] = event
        var newlyApplied: [LioV4TurnWireEvent] = []
        while let next = buffered.removeValue(forKey: lastAppliedSeq + 1) {
            if terminalReached {
                // Single terminal event invariant: ignore anything after end/stop.
                break
            }
            let idx = appliedEvents.count
            appliedEvents.append(next)
            appliedIndexBySeq[next.seq] = idx
            lastAppliedSeq = next.seq
            newlyApplied.append(next)
            if next.eventType.isTerminal {
                terminalReached = true
            }
        }
        return LioV4CursorIngestResult(newlyApplied: newlyApplied)
    }

    /// Reconciles a `GET /v2/turns/{turn_id}/snapshot` response after `410 Gone`.
    public mutating func applyAuthorizedSnapshot(_ snapshot: LioV4TurnSnapshotResponse) -> LioV4SnapshotReconcileResult {
        guard snapshot.turnId == turnId else {
            return LioV4SnapshotReconcileResult(
                reconciledPreWindowEvents: [],
                snapshotOverwrittenEvents: [],
                snapshotNewlyAppliedEvents: [],
                preWindowFailClosedTriggered: false
            )
        }

        // Always clear out-of-order buffer on snapshot reconciliation.
        buffered.removeAll()

        let sortedSnapshotEvents = snapshot.events.sorted { $0.seq < $1.seq }
        let minSnapSeq = sortedSnapshotEvents.first?.seq ?? (snapshot.lastSeq + 1)
        let epochDriftedOrUnknown = (lastKnownMemoryEpoch == nil)
            || !LioV4Epoch.equal(snapshot.memoryEpoch, lastKnownMemoryEpoch)

        var reconciledPreWindow: [LioV4TurnWireEvent] = []
        let triggerFailClosed = minSnapSeq > 1 && epochDriftedOrUnknown

        if triggerFailClosed {
            for idx in appliedEvents.indices {
                let existing = appliedEvents[idx]
                guard existing.seq < minSnapSeq else { continue }
                if existing.eventType == .receipt && !existing.tombstone {
                    let redactedReceipt = existing.asRedactedCommittedReceipt()
                    appliedEvents[idx] = redactedReceipt
                    reconciledPreWindow.append(redactedReceipt)
                    revocationOverwriteCount += 1
                } else if !existing.tombstone {
                    let tomb = existing.asFailClosedTombstone()
                    appliedEvents[idx] = tomb
                    reconciledPreWindow.append(tomb)
                    revocationOverwriteCount += 1
                }
            }
        }

        var overwrittenFromSnapshot: [LioV4TurnWireEvent] = []
        var newlyAppliedFromSnapshot: [LioV4TurnWireEvent] = []
        for ev in sortedSnapshotEvents {
            if let existingIdx = appliedIndexBySeq[ev.seq] {
                if appliedEvents[existingIdx] != ev {
                    appliedEvents[existingIdx] = ev
                    overwrittenFromSnapshot.append(ev)
                    if ev.tombstone || ev.redacted {
                        revocationOverwriteCount += 1
                    }
                }
            } else {
                appliedEvents.append(ev)
                newlyAppliedFromSnapshot.append(ev)
            }
            if ev.eventType.isTerminal {
                terminalReached = true
            }
        }

        // Keep strictly sorted by seq and rebuild index map.
        appliedEvents.sort { $0.seq < $1.seq }
        appliedIndexBySeq = Dictionary(uniqueKeysWithValues: appliedEvents.enumerated().map { ($1.seq, $0) })
        lastAppliedSeq = max(lastAppliedSeq, snapshot.lastSeq, appliedEvents.last?.seq ?? 0)
        lastKnownMemoryEpoch = snapshot.memoryEpoch
        if snapshot.status == .completed || snapshot.status == .stopped {
            terminalReached = true
        }

        return LioV4SnapshotReconcileResult(
            reconciledPreWindowEvents: reconciledPreWindow,
            snapshotOverwrittenEvents: overwrittenFromSnapshot,
            snapshotNewlyAppliedEvents: newlyAppliedFromSnapshot,
            preWindowFailClosedTriggered: triggerFailClosed
        )
    }
}

// MARK: - Incremental Zero-Coalescing SSE Frame Parser (Case #25)

public struct LioV4SSEParsedFrame: Equatable, Sendable {
    public let event: String?
    public let id: String?
    public let data: String

    public init(event: String?, id: String?, data: String) {
        self.event = event
        self.id = id
        self.data = data
    }
}

/// Incremental line-by-line SSE parser that emits every frame immediately on blank line
/// with zero artificial buffering/coalescing.
public struct LioV4SSELineParser: Sendable {
    private var carry: String = ""
    private var currentEvent: String?
    private var currentId: String?
    private var dataLines: [String] = []

    public init() {}

    public mutating func feed(_ chunk: String) -> [LioV4SSEParsedFrame] {
        let normalized = chunk.replacingOccurrences(of: "\r\n", with: "\n")
            .replacingOccurrences(of: "\r", with: "\n")
        carry.append(normalized)

        var frames: [LioV4SSEParsedFrame] = []
        while let nlIndex = carry.firstIndex(of: "\n") {
            let line = String(carry[..<nlIndex])
            carry.removeSubrange(...nlIndex)
            if let frame = processLine(line) {
                frames.append(frame)
            }
        }
        return frames
    }

    public mutating func finish() -> [LioV4SSEParsedFrame] {
        var frames: [LioV4SSEParsedFrame] = []
        if !carry.isEmpty {
            let remaining = carry
            carry = ""
            if let frame = processLine(remaining) {
                frames.append(frame)
            }
        }
        if let trailing = flushCurrentFrame() {
            frames.append(trailing)
        }
        return frames
    }

    private mutating func processLine(_ line: String) -> LioV4SSEParsedFrame? {
        if line.isEmpty {
            return flushCurrentFrame()
        }
        if line.hasPrefix(":") {
            // SSE heartbeat/comment line.
            return nil
        }
        let field: String
        let value: String
        if let colon = line.firstIndex(of: ":") {
            field = String(line[..<colon])
            let afterColon = line.index(after: colon)
            var rawVal = String(line[afterColon...])
            if rawVal.hasPrefix(" ") {
                rawVal.removeFirst()
            }
            value = rawVal
        } else {
            field = line
            value = ""
        }

        switch field {
        case "event":
            currentEvent = value
        case "id":
            currentId = value
        case "data":
            dataLines.append(value)
        default:
            break
        }
        return nil
    }

    private mutating func flushCurrentFrame() -> LioV4SSEParsedFrame? {
        defer {
            currentEvent = nil
            currentId = nil
            dataLines.removeAll(keepingCapacity: true)
        }
        guard !dataLines.isEmpty else { return nil }
        return LioV4SSEParsedFrame(
            event: currentEvent,
            id: currentId,
            data: dataLines.joined(separator: "\n")
        )
    }

    public static func decodeWireEvent(from frame: LioV4SSEParsedFrame) throws -> LioV4TurnWireEvent {
        let data = Data(frame.data.utf8)
        do {
            return try JSONDecoder().decode(LioV4TurnWireEvent.self, from: data)
        } catch {
            throw LioV4ServerError.invalidWire("Failed to decode TurnWireEvent: \(error)")
        }
    }
}

/// Live raw-byte SSE framing decoder that preserves empty lines (`\n\n`, `\r\n\r\n`, `\r\r`),
/// avoiding Foundation `AsyncBytes.lines` silently dropping blank lines and coalescing entire streams until EOF (P0-1).
public struct LioV4SSEByteStreamDecoder: Sendable {
    private var lineBytes: [UInt8] = []
    private var sawCR: Bool = false
    private var parser = LioV4SSELineParser()

    public init() {}

    public mutating func appendByte(_ byte: UInt8) -> [LioV4SSEParsedFrame] {
        if byte == 0x0D { // '\r'
            sawCR = true
            return emitCurrentLine()
        }
        if byte == 0x0A { // '\n'
            if sawCR {
                // Second byte of CRLF; line was already emitted on CR.
                sawCR = false
                return []
            }
            return emitCurrentLine()
        }
        sawCR = false
        lineBytes.append(byte)
        return []
    }

    public mutating func appendBytes<S: Sequence>(_ bytes: S) -> [LioV4SSEParsedFrame] where S.Element == UInt8 {
        var frames: [LioV4SSEParsedFrame] = []
        for byte in bytes {
            let emitted = appendByte(byte)
            if !emitted.isEmpty {
                frames.append(contentsOf: emitted)
            }
        }
        return frames
    }

    public mutating func finish() -> [LioV4SSEParsedFrame] {
        var frames: [LioV4SSEParsedFrame] = []
        if !lineBytes.isEmpty {
            frames.append(contentsOf: emitCurrentLine())
        }
        frames.append(contentsOf: parser.finish())
        return frames
    }

    private mutating func emitCurrentLine() -> [LioV4SSEParsedFrame] {
        let line = String(decoding: lineBytes, as: UTF8.self)
        lineBytes.removeAll(keepingCapacity: true)
        return parser.feed(line + "\n")
    }
}

// MARK: - SSE v2 Transport & Streaming Client (Cases #06/#16/#24/#25/#28)

public protocol LioV4SSETransport: Sendable {
    func createTurn(_ request: LioV4TurnCreateRequest) async throws -> LioV4TurnCreateResponse
    func openEventStream(
        turnId: String,
        afterSeq: Int,
        lastEventId: String?
    ) async throws -> AsyncThrowingStream<LioV4TurnWireEvent, Error>
    func fetchSnapshot(turnId: String) async throws -> LioV4TurnSnapshotResponse
}

/// Outcome of dynamically checking an arriving chunk against the current active view generation (Case #06).
public enum LioV4ChunkRoute: Equatable, Sendable {
    case appliedToActiveFocus
    case routedToOriginTask(originEpisodeId: String)
    case droppedStaleView
}

/// Callback event emitted by `LioV4SSEClient` for each reconciled event (including in-place revocation overwrites!).
public struct LioV4StreamDelivery: Equatable, Sendable {
    public let event: LioV4TurnWireEvent
    public let route: LioV4ChunkRoute
    public let isRevocationOverwrite: Bool
    public let metrics: LioV4TurnMetrics

    public init(
        event: LioV4TurnWireEvent,
        route: LioV4ChunkRoute,
        isRevocationOverwrite: Bool,
        metrics: LioV4TurnMetrics
    ) {
        self.event = event
        self.route = route
        self.isRevocationOverwrite = isRevocationOverwrite
        self.metrics = metrics
    }
}

public struct LioV4TurnStreamResult: Equatable, Sendable {
    public let createResponse: LioV4TurnCreateResponse
    public let appliedEvents: [LioV4TurnWireEvent]
    public let metrics: LioV4TurnMetrics
    public let reconnectCount: Int
    public let snapshotFallbackCount: Int
    public let finalMemoryEpoch: Int?
    public let staleSessionAborted: Bool

    public init(
        createResponse: LioV4TurnCreateResponse,
        appliedEvents: [LioV4TurnWireEvent],
        metrics: LioV4TurnMetrics,
        reconnectCount: Int,
        snapshotFallbackCount: Int,
        finalMemoryEpoch: Int?,
        staleSessionAborted: Bool
    ) {
        self.createResponse = createResponse
        self.appliedEvents = appliedEvents
        self.metrics = metrics
        self.reconnectCount = reconnectCount
        self.snapshotFallbackCount = snapshotFallbackCount
        self.finalMemoryEpoch = finalMemoryEpoch
        self.staleSessionAborted = staleSessionAborted
    }
}

/// Orchestrates `POST /v2/turns` + continuous-cursor SSE reconnect + `410` snapshot fallback
/// + per-chunk dynamic view-generation anti-hijacking + monotonic `T_useful` metrics.
public final class LioV4SSEClient: Sendable {
    private let transport: any LioV4SSETransport
    private let clock: any LioV4MonotonicClock
    private let maxReconnectAttempts: Int

    public init(
        transport: any LioV4SSETransport,
        clock: any LioV4MonotonicClock = LioV4ContinuousMonotonicClock(),
        maxReconnectAttempts: Int = 5
    ) {
        self.transport = transport
        self.clock = clock
        self.maxReconnectAttempts = max(0, maxReconnectAttempts)
    }

    public func executeTurn(
        request: LioV4TurnCreateRequest,
        activeViewGeneration: @escaping @Sendable () async -> (deviceAlias: String, viewId: String, activeRevision: Int),
        onDelivery: @escaping @Sendable (LioV4StreamDelivery) async -> Void,
        onStaleSession: (@Sendable () async -> Void)? = nil
    ) async throws -> LioV4TurnStreamResult {
        try Task.checkCancellation()
        let sentMono = clock.nowMilliseconds()
        var metrics = LioV4TurnMetrics(sentMonoMs: sentMono)

        let created: LioV4TurnCreateResponse
        do {
            created = try await transport.createTurn(request)
        } catch LioV4ServerError.staleSession {
            if let onStaleSession { await onStaleSession() }
            throw LioV4ServerError.staleSession
        }

        // Explicitly thread initial `memoryEpoch` (`Int?`, nil != 0) into CursorStreamReconciler.
        var reconciler = LioV4CursorReconciler(
            turnId: created.turnId,
            initialMemoryEpoch: created.memoryEpoch
        )
        var reconnectCount = 0
        var snapshotFallbackCount = 0

        @Sendable func resolveRoute() async -> LioV4ChunkRoute {
            let live = await activeViewGeneration()
            guard live.deviceAlias == request.view.deviceAlias,
                  live.viewId == request.view.viewId else {
                return .droppedStaleView
            }
            // P0-3: Reject forged future or negative revisions strictly!
            guard request.view.revision >= 0 && request.view.revision <= live.activeRevision else {
                return .droppedStaleView
            }
            if request.view.revision < live.activeRevision {
                return .routedToOriginTask(originEpisodeId: request.episodeId)
            }
            return .appliedToActiveFocus
        }

        var attempt = 0
        while !reconciler.terminalReached {
            try Task.checkCancellation()
            if attempt > 0 {
                // Cross-platform pitfall #1: ALWAYS clear `_buffered` before reconnecting!
                reconciler.prepareForReconnect()
                reconnectCount += 1
            }

            do {
                let stream = try await transport.openEventStream(
                    turnId: created.turnId,
                    afterSeq: reconciler.resumeAfterSeq,
                    lastEventId: reconciler.resumeLastEventIdHeader
                )
                for try await wireEvent in stream {
                    try Task.checkCancellation()
                    let ingested = reconciler.ingest(wireEvent)
                    let nowMono = clock.nowMilliseconds()

                    for overwritten in ingested.overwrittenEvents {
                        metrics.recordAppliedEvent(overwritten, atMonoMs: nowMono)
                        let route = await resolveRoute()
                        await onDelivery(
                            LioV4StreamDelivery(
                                event: overwritten,
                                route: route,
                                isRevocationOverwrite: true,
                                metrics: metrics
                            )
                        )
                    }

                    for applied in ingested.newlyApplied {
                        metrics.recordAppliedEvent(applied, atMonoMs: nowMono)
                        let route = await resolveRoute()
                        await onDelivery(
                            LioV4StreamDelivery(
                                event: applied,
                                route: route,
                                isRevocationOverwrite: false,
                                metrics: metrics
                            )
                        )
                    }
                }
                if reconciler.terminalReached {
                    break
                }
                // Stream closed cleanly before terminal event (e.g. Wi-Fi -> Cellular handoff): reconnect with cursor!
                attempt += 1
                if attempt > maxReconnectAttempts {
                    break
                }
            } catch is CancellationError {
                throw LioV4ServerError.cancelled
            } catch LioV4ServerError.staleSession {
                if let onStaleSession { await onStaleSession() }
                return LioV4TurnStreamResult(
                    createResponse: created,
                    appliedEvents: reconciler.appliedEvents,
                    metrics: metrics,
                    reconnectCount: reconnectCount,
                    snapshotFallbackCount: snapshotFallbackCount,
                    finalMemoryEpoch: reconciler.lastKnownMemoryEpoch,
                    staleSessionAborted: true
                )
            } catch LioV4ServerError.cursorExpired {
                // 410 Gone -> fetch authorized snapshot and fail-closed reconcile pre-window events.
                snapshotFallbackCount += 1
                let snapshot: LioV4TurnSnapshotResponse
                do {
                    snapshot = try await transport.fetchSnapshot(turnId: created.turnId)
                } catch LioV4ServerError.staleSession {
                    if let onStaleSession { await onStaleSession() }
                    return LioV4TurnStreamResult(
                        createResponse: created,
                        appliedEvents: reconciler.appliedEvents,
                        metrics: metrics,
                        reconnectCount: reconnectCount,
                        snapshotFallbackCount: snapshotFallbackCount,
                        finalMemoryEpoch: reconciler.lastKnownMemoryEpoch,
                        staleSessionAborted: true
                    )
                }
                let snapResult = reconciler.applyAuthorizedSnapshot(snapshot)
                let nowMono = clock.nowMilliseconds()
                for pre in snapResult.reconciledPreWindowEvents {
                    metrics.recordAppliedEvent(pre, atMonoMs: nowMono)
                    let route = await resolveRoute()
                    await onDelivery(
                        LioV4StreamDelivery(
                            event: pre,
                            route: route,
                            isRevocationOverwrite: true,
                            metrics: metrics
                        )
                    )
                }
                for ev in snapResult.snapshotOverwrittenEvents {
                    metrics.recordAppliedEvent(ev, atMonoMs: nowMono)
                    let route = await resolveRoute()
                    await onDelivery(
                        LioV4StreamDelivery(
                            event: ev,
                            route: route,
                            isRevocationOverwrite: true,
                            metrics: metrics
                        )
                    )
                }
                for ev in snapResult.snapshotNewlyAppliedEvents {
                    metrics.recordAppliedEvent(ev, atMonoMs: nowMono)
                    let route = await resolveRoute()
                    await onDelivery(
                        LioV4StreamDelivery(
                            event: ev,
                            route: route,
                            isRevocationOverwrite: false,
                            metrics: metrics
                        )
                    )
                }
                if reconciler.terminalReached {
                    break
                }
                attempt += 1
                if attempt > maxReconnectAttempts {
                    break
                }
            } catch let serverErr as LioV4ServerError {
                switch serverErr {
                case .networkFailure, .permitTimeout:
                    attempt += 1
                    if attempt > maxReconnectAttempts {
                        throw serverErr
                    }
                default:
                    throw serverErr
                }
            } catch {
                attempt += 1
                if attempt > maxReconnectAttempts {
                    throw LioV4ServerError.networkFailure(String(describing: error))
                }
            }
        }

        return LioV4TurnStreamResult(
            createResponse: created,
            appliedEvents: reconciler.appliedEvents,
            metrics: metrics,
            reconnectCount: reconnectCount,
            snapshotFallbackCount: snapshotFallbackCount,
            finalMemoryEpoch: reconciler.lastKnownMemoryEpoch,
            staleSessionAborted: false
        )
    }
}

/// Concrete `URLSession` transport speaking `/v2/turns`, `/v2/turns/{id}/events`, and `/v2/turns/{id}/snapshot`.
public final class LioV4URLSessionTransport: LioV4SSETransport, Sendable {
    private let baseURL: URL
    private let session: URLSession
    private let bearerProvider: @Sendable () async throws -> String

    public init(
        baseURL: URL,
        session: URLSession = .shared,
        bearerProvider: @escaping @Sendable () async throws -> String
    ) {
        self.baseURL = baseURL
        self.session = session
        self.bearerProvider = bearerProvider
    }

    public func createTurn(_ request: LioV4TurnCreateRequest) async throws -> LioV4TurnCreateResponse {
        let token = try await bearerProvider()
        var urlReq = URLRequest(url: baseURL.appendingPathComponent("v2/turns"))
        urlReq.httpMethod = "POST"
        urlReq.setValue("application/json", forHTTPHeaderField: "Content-Type")
        urlReq.setValue("application/json", forHTTPHeaderField: "Accept")
        urlReq.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        urlReq.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        urlReq.httpBody = try JSONEncoder().encode(request)

        let (data, response) = try await session.data(for: urlReq)
        guard let http = response as? HTTPURLResponse else {
            throw LioV4ServerError.networkFailure("non-HTTP response")
        }
        guard http.statusCode == 200 else {
            throw Self.mapHTTPError(statusCode: http.statusCode, data: data)
        }
        return try JSONDecoder().decode(LioV4TurnCreateResponse.self, from: data)
    }

    public func openEventStream(
        turnId: String,
        afterSeq: Int,
        lastEventId: String?
    ) async throws -> AsyncThrowingStream<LioV4TurnWireEvent, Error> {
        let token = try await bearerProvider()
        guard var components = URLComponents(
            url: baseURL.appendingPathComponent("v2/turns/\(turnId)/events"),
            resolvingAgainstBaseURL: false
        ) else {
            throw LioV4ServerError.invalidWire("invalid events URL")
        }
        components.queryItems = [URLQueryItem(name: "after_seq", value: String(afterSeq))]
        guard let url = components.url else {
            throw LioV4ServerError.invalidWire("failed to build events URL")
        }

        var urlReq = URLRequest(url: url)
        urlReq.httpMethod = "GET"
        urlReq.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        urlReq.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        urlReq.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let lastEventId {
            urlReq.setValue(lastEventId, forHTTPHeaderField: "Last-Event-ID")
        }

        let (bytes, response) = try await session.bytes(for: urlReq)
        guard let http = response as? HTTPURLResponse else {
            throw LioV4ServerError.networkFailure("non-HTTP SSE response")
        }
        if http.statusCode != 200 {
            var errData = Data()
            for try await b in bytes {
                errData.append(b)
                if errData.count >= 16_384 { break }
            }
            throw Self.mapHTTPError(statusCode: http.statusCode, data: errData)
        }

        return AsyncThrowingStream { continuation in
            let task = Task {
                // P0-1: Read raw bytes preserving every empty line (`\n\n` / `\r\n\r\n`) so frames
                // flush immediately upon arrival rather than being swallowed by `bytes.lines` until EOF!
                var byteDecoder = LioV4SSEByteStreamDecoder()
                do {
                    for try await byte in bytes {
                        try Task.checkCancellation()
                        let frames = byteDecoder.appendByte(byte)
                        for frame in frames {
                            let wire = try LioV4SSELineParser.decodeWireEvent(from: frame)
                            continuation.yield(wire)
                        }
                    }
                    for frame in byteDecoder.finish() {
                        let wire = try LioV4SSELineParser.decodeWireEvent(from: frame)
                        continuation.yield(wire)
                    }
                    continuation.finish()
                } catch is CancellationError {
                    continuation.finish(throwing: LioV4ServerError.cancelled)
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in
                task.cancel()
            }
        }
    }

    public func fetchSnapshot(turnId: String) async throws -> LioV4TurnSnapshotResponse {
        let token = try await bearerProvider()
        var urlReq = URLRequest(url: baseURL.appendingPathComponent("v2/turns/\(turnId)/snapshot"))
        urlReq.httpMethod = "GET"
        urlReq.setValue("application/json", forHTTPHeaderField: "Accept")
        urlReq.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        urlReq.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")

        let (data, response) = try await session.data(for: urlReq)
        guard let http = response as? HTTPURLResponse else {
            throw LioV4ServerError.networkFailure("non-HTTP snapshot response")
        }
        guard http.statusCode == 200 else {
            throw Self.mapHTTPError(statusCode: http.statusCode, data: data)
        }
        return try JSONDecoder().decode(LioV4TurnSnapshotResponse.self, from: data)
    }

    public static func mapHTTPError(statusCode: Int, data: Data) -> LioV4ServerError {
        struct ErrorEnvelope: Decodable {
            struct Inner: Decodable {
                let code: String?
                let minRetainedSeq: Int?
                let snapshotURL: String?

                private enum CodingKeys: String, CodingKey {
                    case code
                    case minRetainedSeq = "min_retained_seq"
                    case snapshotURL = "snapshot_url"
                }
            }
            let error: Inner?
            let code: String?
        }

        let decoded = try? JSONDecoder().decode(ErrorEnvelope.self, from: data)
        let code = (decoded?.error?.code ?? decoded?.code ?? "").uppercased()

        switch statusCode {
        case 400:
            return .invalidCursor
        case 401:
            return .unauthorized
        case 404:
            return .notFound
        case 409:
            if code == "STALE_SESSION" {
                return .staleSession
            }
            if code == "FOCUS_REVISION_CONFLICT" {
                return .focusRevisionConflict
            }
            return .requestIdConflict
        case 410:
            return .cursorExpired(
                minRetainedSeq: decoded?.error?.minRetainedSeq ?? 1,
                snapshotURL: decoded?.error?.snapshotURL
            )
        case 503:
            if code == "SERVICE_FAIL_CLOSED" {
                return .serviceFailClosed
            }
            return .permitTimeout
        default:
            return .networkFailure("HTTP \(statusCode) \(code)")
        }
    }
}

// MARK: - Action Reconciler (Cases #13/#14/#28 & Account Isolation)

public enum LioV4ActionOutcome: Equatable, Sendable {
    case inFlight
    case unknownPendingReconcile
    case saved(journeyVersion: Int?, basisId: String?, displayRedacted: Bool)
    case notSavedStale(latestJourneyVersion: Int?)
    case conflict409Permanent
}

public struct LioV4TrackedAction: Equatable, Sendable {
    public let actionId: String
    public let payloadDigest: String
    public let accountScope: String
    public var outcome: LioV4ActionOutcome

    public init(
        actionId: String,
        payloadDigest: String,
        accountScope: String,
        outcome: LioV4ActionOutcome
    ) {
        self.actionId = actionId
        self.payloadDigest = payloadDigest
        self.accountScope = accountScope
        self.outcome = outcome
    }
}

public enum LioV4ActionSubmitDecision: Equatable, Sendable {
    /// Safe to transmit to server for the first time.
    case proceedNewSend(actionId: String, payloadDigest: String)
    /// Same `action_id` and same payload already in-flight -> coalesce (zero duplicate send!).
    case coalesceInFlight(actionId: String)
    /// Already confirmed SAVED -> return authoritative receipt without re-sending.
    case alreadySaved(LioV4TrackedAction)
    /// Response previously dropped -> MUST reconcile original `action_id` (NEVER fail or mint a new ID!).
    case mustReconcileOriginal(actionId: String)
    /// Previously hit `409 CONFLICT` or mismatched payload -> PERMANENTLY blocked even on original payload!
    case blockedPermanentConflict409(actionId: String)
    /// Stale journey version -> surface new Diff to traveler.
    case notSavedStale(latestJourneyVersion: Int?)
    /// Unauthenticated / wrong account scope -> refuse.
    case rejectedAccountMismatch
}

/// Account-scoped idempotent action reconciler (Cases #13, #14, #28).
///
/// Guarantees:
/// - Once `409 CONFLICT` occurs for an `action_id`, it is PERMANENTLY poisoned and NEVER resent,
///   even if subsequently submitted with the original `payloadDigest`.
/// - `UNKNOWN` records are isolated per `accountScope`: preserved across foreground reconnects,
///   immediately wiped on account switch, sign-out, or `409 stale_session`.
/// - Never mints a replacement `action_id` or reports failure for an `UNKNOWN` action.
public struct LioV4ActionReconciler: Equatable, Sendable {
    public private(set) var boundAccountScope: String?
    private var actionsById: [String: LioV4TrackedAction] = [:]

    public init(accountScope: String? = nil) {
        self.boundAccountScope = accountScope
    }

    public static func payloadDigest(for payloadUTF8: Data) -> String {
        let digest = SHA256.hash(data: payloadUTF8)
        return digest.map { String(format: "%02x", $0) }.joined()
    }

    public static func payloadDigest(for canonicalString: String) -> String {
        payloadDigest(for: Data(canonicalString.utf8))
    }

    public var pendingUnknownActionIds: [String] {
        actionsById.values
            .filter { $0.outcome == .unknownPendingReconcile }
            .map(\.actionId)
            .sorted()
    }

    public func trackedAction(for actionId: String) -> LioV4TrackedAction? {
        actionsById[actionId]
    }

    /// Evaluates whether an action submission may proceed, coalesce, reconcile, or must be blocked.
    public mutating func beginSubmission(
        actionId: String,
        payloadDigest: String,
        accountScope: String
    ) -> LioV4ActionSubmitDecision {
        guard !accountScope.isEmpty, !actionId.isEmpty else {
            return .rejectedAccountMismatch
        }
        if let bound = boundAccountScope, bound != accountScope {
            return .rejectedAccountMismatch
        }
        if boundAccountScope == nil {
            boundAccountScope = accountScope
        }

        if var existing = actionsById[actionId] {
            // Once permanently 409-conflicted, NEVER resend even with the original payload digest!
            if existing.outcome == .conflict409Permanent {
                return .blockedPermanentConflict409(actionId: actionId)
            }
            // Same action_id with DIFFERENT payload -> permanently poison as 409 conflict!
            if existing.payloadDigest != payloadDigest {
                existing.outcome = .conflict409Permanent
                actionsById[actionId] = existing
                return .blockedPermanentConflict409(actionId: actionId)
            }
            switch existing.outcome {
            case .inFlight:
                return .coalesceInFlight(actionId: actionId)
            case .unknownPendingReconcile:
                return .mustReconcileOriginal(actionId: actionId)
            case .saved:
                return .alreadySaved(existing)
            case .notSavedStale(let latest):
                return .notSavedStale(latestJourneyVersion: latest)
            case .conflict409Permanent:
                return .blockedPermanentConflict409(actionId: actionId)
            }
        }

        actionsById[actionId] = LioV4TrackedAction(
            actionId: actionId,
            payloadDigest: payloadDigest,
            accountScope: accountScope,
            outcome: .inFlight
        )
        return .proceedNewSend(actionId: actionId, payloadDigest: payloadDigest)
    }

    /// Marks an in-flight action as `UNKNOWN` when the response drops (never reports failure or swaps ID).
    public mutating func markUnknownDroppedResponse(actionId: String) {
        guard var existing = actionsById[actionId] else { return }
        guard existing.outcome != .conflict409Permanent else { return }
        if case .saved = existing.outcome { return }
        existing.outcome = .unknownPendingReconcile
        actionsById[actionId] = existing
    }

    /// Records a server `409 CONFLICT`: permanently locks this `action_id` against all future resends.
    public mutating func recordServerConflict409(actionId: String, payloadDigest: String? = nil) {
        if var existing = actionsById[actionId] {
            existing.outcome = .conflict409Permanent
            actionsById[actionId] = existing
        } else if let accountScope = boundAccountScope {
            actionsById[actionId] = LioV4TrackedAction(
                actionId: actionId,
                payloadDigest: payloadDigest ?? "",
                accountScope: accountScope,
                outcome: .conflict409Permanent
            )
        }
    }

    /// Records an authoritative `SAVED` receipt (Case #14 / Case #28, preserving `SAVED` even when display is redacted).
    public mutating func recordCommittedReceipt(
        actionId: String,
        journeyVersion: Int?,
        basisId: String?,
        displayRedacted: Bool = false
    ) {
        guard var existing = actionsById[actionId] else { return }
        guard existing.outcome != .conflict409Permanent else { return }
        existing.outcome = .saved(
            journeyVersion: journeyVersion,
            basisId: basisId,
            displayRedacted: displayRedacted
        )
        actionsById[actionId] = existing
    }

    /// Records `NOT_SAVED/stale` so UI can show fresh Diff instead of silent dual-success (Case #13).
    public mutating func recordNotSavedStale(actionId: String, latestJourneyVersion: Int?) {
        guard var existing = actionsById[actionId] else { return }
        guard existing.outcome != .conflict409Permanent else { return }
        existing.outcome = .notSavedStale(latestJourneyVersion: latestJourneyVersion)
        actionsById[actionId] = existing
    }

    /// Foreground reconnect for the SAME account preserves `UNKNOWN` reconciliation entries.
    /// If account scope differs, fails closed and wipes everything.
    public mutating func handleForegroundReconnect(accountScope: String?) {
        guard let accountScope, !accountScope.isEmpty, accountScope == boundAccountScope else {
            resetForAccountChange(newAccountScope: accountScope)
            return
        }
        // Keep all UNKNOWN and committed records intact for the same account.
    }

    /// Account switch, sign-out, or `409 stale_session`: immediately clears all tracked actions.
    public mutating func resetForAccountChange(newAccountScope: String?) {
        actionsById.removeAll()
        boundAccountScope = (newAccountScope?.isEmpty == false) ? newAccountScope : nil
    }
}
