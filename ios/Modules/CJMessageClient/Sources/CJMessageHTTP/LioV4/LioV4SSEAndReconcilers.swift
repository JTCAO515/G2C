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

    public mutating func recordAppliedEvent(
        _ event: LioV4TurnWireEvent,
        atMonoMs nowMonoMs: Double,
        isVisibleSurface: Bool = true,
        batchComplete: Bool = true
    ) {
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
            guard isVisibleSurface,
                  batchComplete,
                  Self.isGenuinelyUsefulContentEvent(event) else { return }
            if event.eventType == .verifiedBlock {
                verifiedBlockCount += 1
            }
            if tUsefulMs == nil {
                tUsefulMs = elapsed
                firstUsefulSeq = event.seq
            }
            if tTextMs == nil && Self.hasReadableProse(event) {
                tTextMs = elapsed
            }

        case .receipt:
            if event.redacted {
                redactedReceiptCount += 1
            }
            guard isVisibleSurface,
                  Self.isAuthoritativeSavedReceipt(event) else { return }
            if tSaveMs == nil {
                tSaveMs = elapsed
            }
            if tUsefulMs == nil {
                tUsefulMs = elapsed
                firstUsefulSeq = event.seq
            }
        }
    }

    private static let nonUsefulKinds: Set<String> = [
        "status", "skeleton", "clarify", "clarification", "help", "emergency",
        "thinking", "metadata", "meta", "placeholder", "loading", "tool_action_strip", "buttons",
    ]

    private static let proseKeys: [String] = [
        "text", "content", "body_markdown", "markdown", "body", "summary", "answer", "message",
    ]

    private static let displayKeys: [String] = [
        "text", "content", "body_markdown", "markdown", "body", "summary", "answer", "message",
        "title", "headline", "name", "name_zh", "name_en", "venue_name", "place_name", "city_name",
        "label", "description", "subtitle",
    ]

    private static func isNonEmptyString(_ value: LioV4JSONValue?) -> Bool {
        guard case .string(let text)? = value else { return false }
        return !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private static func isDisqualifiedPayload(_ payload: [String: LioV4JSONValue]) -> Bool {
        if payload["skeleton"]?.boolValue == true { return true }
        if payload["verified"]?.boolValue == false { return true }
        if payload["provenance_complete"]?.boolValue == false { return true }
        if payload["plan_verified"]?.boolValue == false { return true }
        if payload["partial_plan"]?.boolValue == true { return true }
        if payload["batch_complete"]?.boolValue == false { return true }
        if payload["hidden"]?.boolValue == true { return true }
        if payload["visible"]?.boolValue == false { return true }
        if payload["surface_visible"]?.boolValue == false { return true }
        if payload["background"]?.boolValue == true { return true }
        if payload["expired"]?.boolValue == true { return true }
        if payload["asset_invalid"]?.boolValue == true { return true }
        if payload["action"]?.stringValue?.lowercased() == "reselect_required" { return true }
        for kindKey in ["kind", "ui_kind", "block_kind", "type"] {
            if let kind = payload[kindKey]?.stringValue?.lowercased(),
               nonUsefulKinds.contains(kind) {
                return true
            }
        }
        return false
    }

    private static func hasReadableDisplayField(in object: [String: LioV4JSONValue]) -> Bool {
        if isDisqualifiedPayload(object) { return false }
        let blockType = (object["kind"]?.stringValue ?? object["type"]?.stringValue)?.lowercased()
        if let blockType,
           ["tool_action_strip", "skeleton", "clarify", "help", "metadata", "meta", "buttons"].contains(blockType) {
            return false
        }
        if blockType == "place_card", case .object(let placeObj)? = object["place"] {
            return hasReadableDisplayField(in: placeObj)
        }
        if blockType == "place_carousel", case .array(let places)? = object["places"] {
            return hasReadableArrayElement(places)
        }
        if blockType == "trip_diff_card",
           isNonEmptyString(object["proposal_ref"]),
           let changes = object["change_count"]?.intValue, changes >= 1 {
            return true
        }
        if blockType == "inline_widget",
           isNonEmptyString(object["widget"]),
           isNonEmptyString(object["snapshot_ref"]) {
            return true
        }
        if blockType == "commerce_action_card",
           isNonEmptyString(object["seller"]),
           isNonEmptyString(object["mor"]) {
            return true
        }
        for key in displayKeys {
            if isNonEmptyString(object[key]) { return true }
        }
        if isNonEmptyString(object["city_label"]) { return true }
        if case .array(let runs)? = object["runs"] {
            for run in runs {
                if case .object(let runObj) = run,
                   isNonEmptyString(runObj["text"]) || isNonEmptyString(runObj["label"]) {
                    return true
                }
            }
        }
        if case .array(let nested)? = object["stops"], hasReadableArrayElement(nested) { return true }
        if case .array(let nested)? = object["items"], hasReadableArrayElement(nested) { return true }
        if case .array(let nested)? = object["days"], hasReadableArrayElement(nested) { return true }
        if case .array(let nested)? = object["segments"], hasReadableArrayElement(nested) { return true }
        if case .array(let nested)? = object["places"], hasReadableArrayElement(nested) { return true }
        return false
    }

    private static func hasReadableArrayElement(_ array: [LioV4JSONValue]) -> Bool {
        for element in array {
            switch element {
            case .string(let s) where !s.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty:
                return true
            case .object(let obj) where hasReadableDisplayField(in: obj):
                return true
            default:
                continue
            }
        }
        return false
    }

    /// Returns true when the event carries actual non-empty readable prose text (distinct from metadata or pure cards).
    public static func hasReadableProse(_ event: LioV4TurnWireEvent) -> Bool {
        guard !event.tombstone,
              event.eventType == .verifiedBlock || event.eventType == .proposal,
              let payload = event.payload,
              !payload.isEmpty,
              !isDisqualifiedPayload(payload) else {
            return false
        }
        for key in proseKeys {
            if isNonEmptyString(payload[key]) { return true }
        }
        if case .array(let blocks)? = payload["blocks"] {
            for blk in blocks {
                guard case .object(let obj) = blk, !isDisqualifiedPayload(obj) else { continue }
                let blockType = (obj["kind"]?.stringValue ?? obj["type"]?.stringValue)?.lowercased()
                if blockType == "prose" || blockType == "text" {
                    if isNonEmptyString(obj["text"]) || isNonEmptyString(obj["body"]) { return true }
                    if case .array(let runs)? = obj["runs"] {
                        for run in runs {
                            if case .object(let runObj) = run, isNonEmptyString(runObj["text"]) {
                                return true
                            }
                        }
                    }
                }
            }
        }
        return false
    }

    /// Returns true ONLY when an event carries verified, visible, non-skeleton, non-clarification, non-help,
    /// positive readable text or valid structured readable content (P07 / R05: bare `block_id`/metadata NEVER counts!).
    public static func isGenuinelyUsefulContentEvent(_ event: LioV4TurnWireEvent) -> Bool {
        guard !event.tombstone,
              event.eventType == .verifiedBlock || event.eventType == .proposal,
              let payload = event.payload,
              !payload.isEmpty,
              !isDisqualifiedPayload(payload) else {
            return false
        }
        // P1-5: Explicitly present empty/whitespace/null `text` or `content` disqualifies the block.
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
        if hasReadableProse(event) {
            return true
        }
        // Structured readable content (AnswerBlock v2 cards/blocks, verified plan items/stops/days/panels/proposals).
        let structuredArrayKeys = ["blocks", "cards", "places", "stops", "days", "items", "compare_panels", "sections"]
        for key in structuredArrayKeys {
            if case .array(let arr)? = payload[key], hasReadableArrayElement(arr) {
                return true
            }
        }
        let structuredObjectKeys = ["proposal", "draft", "share_card", "offline_card", "card"]
        for key in structuredObjectKeys {
            if case .object(let obj)? = payload[key], hasReadableDisplayField(in: obj) {
                return true
            }
        }
        // Proposal events with explicit venue/title + readable details (excluding metadata-only keys).
        if event.eventType == .proposal {
            for key in ["venue_name", "venueName", "title", "headline", "localDateLabel"] {
                if isNonEmptyString(payload[key]) { return true }
            }
        }
        return false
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
    public let wasConflict: Bool
    public let wasResurrectionBlocked: Bool

    public init(
        newlyApplied: [LioV4TurnWireEvent] = [],
        overwrittenEvents: [LioV4TurnWireEvent] = [],
        wasDuplicate: Bool = false,
        wasBufferedOutOfOrder: Bool = false,
        wasConflict: Bool = false,
        wasResurrectionBlocked: Bool = false
    ) {
        self.newlyApplied = newlyApplied
        self.overwrittenEvents = overwrittenEvents
        self.wasDuplicate = wasDuplicate
        self.wasBufferedOutOfOrder = wasBufferedOutOfOrder
        self.wasConflict = wasConflict
        self.wasResurrectionBlocked = wasResurrectionBlocked
    }
}

public struct LioV4SnapshotReconcileResult: Equatable, Sendable {
    public let reconciledPreWindowEvents: [LioV4TurnWireEvent]
    /// Events already applied whose contents were overwritten (e.g. tombstoned/redacted) by the snapshot.
    public let snapshotOverwrittenEvents: [LioV4TurnWireEvent]
    /// Brand-new sequence events added by the snapshot (never previously applied).
    public let snapshotNewlyAppliedEvents: [LioV4TurnWireEvent]
    public let preWindowFailClosedTriggered: Bool
    /// True when the snapshot carried a lower or regressed `memoryEpoch` and was dropped (P01).
    public let staleEpochRejected: Bool
    /// True when the snapshot had an unaccounted internal or tail sequence gap (e.g. `[1, 3]`, P05).
    public let hasInternalGap: Bool
    /// Specific missing sequence numbers detected inside the snapshot window.
    public let missingSeqs: [Int]
    /// True when a same-seq payload conflict or tombstone resurrection attempt was blocked fail-closed (R03 / R04).
    public let hasSequenceConflict: Bool
    /// True when the caller MUST re-sync / re-pull from `resumeAfterSeq` instead of trusting completeness.
    public let needsResync: Bool

    public var snapshotAppliedOrUpdated: [LioV4TurnWireEvent] {
        snapshotOverwrittenEvents + snapshotNewlyAppliedEvents
    }

    public init(
        reconciledPreWindowEvents: [LioV4TurnWireEvent],
        snapshotOverwrittenEvents: [LioV4TurnWireEvent],
        snapshotNewlyAppliedEvents: [LioV4TurnWireEvent],
        preWindowFailClosedTriggered: Bool,
        staleEpochRejected: Bool = false,
        hasInternalGap: Bool = false,
        missingSeqs: [Int] = [],
        hasSequenceConflict: Bool = false,
        needsResync: Bool = false
    ) {
        self.reconciledPreWindowEvents = reconciledPreWindowEvents
        self.snapshotOverwrittenEvents = snapshotOverwrittenEvents
        self.snapshotNewlyAppliedEvents = snapshotNewlyAppliedEvents
        self.preWindowFailClosedTriggered = preWindowFailClosedTriggered
        self.staleEpochRejected = staleEpochRejected
        self.hasInternalGap = hasInternalGap
        self.missingSeqs = missingSeqs
        self.hasSequenceConflict = hasSequenceConflict
        self.needsResync = needsResync
    }
}

/// Strict ordered SSE v2 cursor reconciler implementing every Build 109 hardening rule:
/// 1. Strictly monotonic `lastKnownMemoryEpoch: Int?` (`nil` distinct from `0`): late snapshots with a lower
///    or regressed `memoryEpoch` are rejected outright and NEVER regress epoch or resurrect tombstones (P01 / R03).
/// 2. Strict one-way privacy restriction lattice per `seq` (`normal < redacted < tombstone`): once tombstoned,
///    a slot can NEVER be restored to plaintext — even by a same-epoch snapshot or replayed event (P01 / R03).
/// 3. Contiguous-prefix cursor advancement: snapshots with internal gaps like `[1, 3]` advance ONLY across
///    the contiguous covered prefix (`1`) and mark `needsResync = true` with `missingSeqs = [2]` (P05 / R04).
/// 4. Same-seq conflicting content fails closed without overwriting or re-triggering write/receipt actions (R04).
/// 5. `prepareForReconnect()` clears out-of-order `_buffered` events before reconnecting.
public struct LioV4CursorReconciler: Equatable, Sendable {
    public let turnId: String
    public private(set) var lastKnownMemoryEpoch: Int?
    public private(set) var lastAppliedSeq: Int = 0
    public private(set) var appliedEvents: [LioV4TurnWireEvent] = []
    private var appliedIndexBySeq: [Int: Int] = [:]
    private var buffered: [Int: LioV4TurnWireEvent] = [:]
    private var tombstonedSeqs: Set<Int> = []
    private var redactedSeqs: Set<Int> = []
    public private(set) var terminalReached: Bool = false
    public private(set) var duplicateCount: Int = 0
    public private(set) var outOfOrderCount: Int = 0
    public private(set) var revocationOverwriteCount: Int = 0
    public private(set) var staleEpochRejectedCount: Int = 0
    public private(set) var sequenceConflictCount: Int = 0
    public private(set) var needsResync: Bool = false
    public private(set) var missingGapSeqs: [Int] = []
    public let answerBlockIsChinese: Bool?
    public let answerBlockAuthorizedTools: Set<LioV4AnswerBlockV2Tool>?
    private let answerBlockNow: (@Sendable () -> Date)?

    public init(
        turnId: String,
        initialMemoryEpoch: Int?,
        answerBlockNow: (@Sendable () -> Date)? = nil,
        answerBlockIsChinese: Bool? = nil,
        answerBlockAuthorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) {
        self.turnId = turnId
        self.lastKnownMemoryEpoch = initialMemoryEpoch
        self.answerBlockNow = answerBlockNow
        self.answerBlockIsChinese = answerBlockIsChinese
        self.answerBlockAuthorizedTools = answerBlockAuthorizedTools
    }

    public static func == (lhs: LioV4CursorReconciler, rhs: LioV4CursorReconciler) -> Bool {
        lhs.turnId == rhs.turnId
            && lhs.lastKnownMemoryEpoch == rhs.lastKnownMemoryEpoch
            && lhs.lastAppliedSeq == rhs.lastAppliedSeq
            && lhs.appliedEvents == rhs.appliedEvents
            && lhs.appliedIndexBySeq == rhs.appliedIndexBySeq
            && lhs.buffered == rhs.buffered
            && lhs.tombstonedSeqs == rhs.tombstonedSeqs
            && lhs.redactedSeqs == rhs.redactedSeqs
            && lhs.terminalReached == rhs.terminalReached
            && lhs.duplicateCount == rhs.duplicateCount
            && lhs.outOfOrderCount == rhs.outOfOrderCount
            && lhs.revocationOverwriteCount == rhs.revocationOverwriteCount
            && lhs.staleEpochRejectedCount == rhs.staleEpochRejectedCount
            && lhs.sequenceConflictCount == rhs.sequenceConflictCount
            && lhs.needsResync == rhs.needsResync
            && lhs.missingGapSeqs == rhs.missingGapSeqs
            && lhs.answerBlockIsChinese == rhs.answerBlockIsChinese
            && lhs.answerBlockAuthorizedTools == rhs.answerBlockAuthorizedTools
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

    private static func restrictionRank(_ event: LioV4TurnWireEvent) -> Int {
        if event.tombstone { return 2 }
        if event.redacted { return 1 }
        return 0
    }

    private static func isEpochRegression(current: Int?, incoming: Int?) -> Bool {
        guard let cur = current else {
            return false
        }
        guard let inc = incoming else {
            // An initialized epoch (>= 0) can NEVER regress back to unobserved `nil`.
            return true
        }
        return inc < cur
    }

    private mutating func recordRestriction(_ event: LioV4TurnWireEvent) {
        if event.tombstone {
            tombstonedSeqs.insert(event.seq)
            redactedSeqs.remove(event.seq)
        } else if event.redacted {
            redactedSeqs.insert(event.seq)
        }
    }

    /// MUST be called before every SSE reconnect attempt to prevent stale pre-disconnect
    /// out-of-order frames from leaking across re-authorization boundaries.
    public mutating func prepareForReconnect() {
        buffered.removeAll()
    }

    public mutating func ingest(_ rawEvent: LioV4TurnWireEvent) -> LioV4CursorIngestResult {
        guard rawEvent.turnId == turnId else {
            return LioV4CursorIngestResult()
        }
        // Closed AnswerBlock.v2 inbound gate on direct reconciler ingestion (#A01 P0-03 / R1 P1-3).
        let event = LioV4SSELineParser.sanitizeWireEventAnswerBlockV2(
            rawEvent,
            now: answerBlockNow?() ?? Date(),
            isChinese: answerBlockIsChinese,
            authorizedTools: answerBlockAuthorizedTools
        )

        let incomingRank = Self.restrictionRank(event)

        // Already-applied `seq`: strictly enforce one-way restriction lattice + conflict fail-closed!
        if let existingIdx = appliedIndexBySeq[event.seq] {
            let existing = appliedEvents[existingIdx]
            let existingRank = max(
                Self.restrictionRank(existing),
                tombstonedSeqs.contains(event.seq) ? 2 : (redactedSeqs.contains(event.seq) ? 1 : 0)
            )
            if incomingRank > existingRank {
                appliedEvents[existingIdx] = event
                recordRestriction(event)
                revocationOverwriteCount += 1
                if event.eventType.isTerminal {
                    terminalReached = true
                }
                return LioV4CursorIngestResult(overwrittenEvents: [event])
            }
            if incomingRank < existingRank {
                sequenceConflictCount += 1
                needsResync = true
                return LioV4CursorIngestResult(wasConflict: true, wasResurrectionBlocked: true)
            }
            if existing == event {
                duplicateCount += 1
                return LioV4CursorIngestResult(wasDuplicate: true)
            }
            // Same seq + same restriction level + different content/type -> fail-closed conflict (never last-writer-wins)!
            sequenceConflictCount += 1
            needsResync = true
            return LioV4CursorIngestResult(wasConflict: true)
        }

        // Already-buffered out-of-order `seq`: enforce same one-way lattice & conflict detection!
        if let existingBuf = buffered[event.seq] {
            let existingRank = max(
                Self.restrictionRank(existingBuf),
                tombstonedSeqs.contains(event.seq) ? 2 : (redactedSeqs.contains(event.seq) ? 1 : 0)
            )
            if incomingRank > existingRank {
                buffered[event.seq] = event
                recordRestriction(event)
                revocationOverwriteCount += 1
                return LioV4CursorIngestResult(wasBufferedOutOfOrder: true)
            }
            if incomingRank < existingRank {
                sequenceConflictCount += 1
                needsResync = true
                return LioV4CursorIngestResult(wasConflict: true, wasResurrectionBlocked: true)
            }
            if existingBuf == event {
                duplicateCount += 1
                return LioV4CursorIngestResult(wasDuplicate: true)
            }
            sequenceConflictCount += 1
            needsResync = true
            return LioV4CursorIngestResult(wasConflict: true)
        }

        // Reject resurrection of any previously tombstoned or redacted seq even if unseen in current arrays.
        if tombstonedSeqs.contains(event.seq) && incomingRank < 2 {
            sequenceConflictCount += 1
            needsResync = true
            return LioV4CursorIngestResult(wasConflict: true, wasResurrectionBlocked: true)
        }
        if redactedSeqs.contains(event.seq) && incomingRank < 1 {
            sequenceConflictCount += 1
            needsResync = true
            return LioV4CursorIngestResult(wasConflict: true, wasResurrectionBlocked: true)
        }

        // Single terminal constraint: ignore new trailing events after terminal end/stop.
        if terminalReached {
            duplicateCount += 1
            return LioV4CursorIngestResult(wasDuplicate: true)
        }

        if event.seq <= lastAppliedSeq {
            duplicateCount += 1
            return LioV4CursorIngestResult(wasDuplicate: true)
        }

        if event.seq > lastAppliedSeq + 1 {
            outOfOrderCount += 1
            buffered[event.seq] = event
            recordRestriction(event)
            return LioV4CursorIngestResult(wasBufferedOutOfOrder: true)
        }

        // Contiguous next event (`event.seq == lastAppliedSeq + 1`): drain all contiguous buffered events.
        buffered[event.seq] = event
        var newlyApplied: [LioV4TurnWireEvent] = []
        while let next = buffered.removeValue(forKey: lastAppliedSeq + 1) {
            if terminalReached {
                buffered.removeAll()
                break
            }
            let idx = appliedEvents.count
            appliedEvents.append(next)
            appliedIndexBySeq[next.seq] = idx
            recordRestriction(next)
            lastAppliedSeq = next.seq
            newlyApplied.append(next)
            if next.eventType.isTerminal {
                terminalReached = true
                buffered.removeAll()
                break
            }
        }
        return LioV4CursorIngestResult(newlyApplied: newlyApplied)
    }

    /// Reconciles a `GET /v2/turns/{turn_id}/snapshot` response after `410 Gone` or resync.
    public mutating func applyAuthorizedSnapshot(
        _ snapshot: LioV4TurnSnapshotResponse,
        authorizedMinRetainedSeq: Int? = nil
    ) -> LioV4SnapshotReconcileResult {
        guard snapshot.turnId == turnId else {
            return LioV4SnapshotReconcileResult(
                reconciledPreWindowEvents: [],
                snapshotOverwrittenEvents: [],
                snapshotNewlyAppliedEvents: [],
                preWindowFailClosedTriggered: false
            )
        }

        // 1. Strict monotonic `memory_epoch` gate (P01 / R03): drop late snapshots from older epochs completely!
        if Self.isEpochRegression(current: lastKnownMemoryEpoch, incoming: snapshot.memoryEpoch) {
            staleEpochRejectedCount += 1
            return LioV4SnapshotReconcileResult(
                reconciledPreWindowEvents: [],
                snapshotOverwrittenEvents: [],
                snapshotNewlyAppliedEvents: [],
                preWindowFailClosedTriggered: false,
                staleEpochRejected: true
            )
        }

        // Always clear out-of-order buffer on accepted snapshot reconciliation.
        buffered.removeAll()

        // 2. Enforce closed AnswerBlock.v2 inbound gate on snapshot events, then validate turn IDs & deduplicate.
        let evalNow = answerBlockNow?() ?? Date()
        let sanitizedSnapshotEvents = snapshot.events.map {
            LioV4SSELineParser.sanitizeWireEventAnswerBlockV2(
                $0,
                now: evalNow,
                isChinese: answerBlockIsChinese,
                authorizedTools: answerBlockAuthorizedTools
            )
        }
        for ev in sanitizedSnapshotEvents {
            if !ev.turnId.isEmpty && ev.turnId != turnId {
                sequenceConflictCount += 1
                needsResync = true
                return LioV4SnapshotReconcileResult(
                    reconciledPreWindowEvents: [],
                    snapshotOverwrittenEvents: [],
                    snapshotNewlyAppliedEvents: [],
                    preWindowFailClosedTriggered: false,
                    hasSequenceConflict: true,
                    needsResync: true
                )
            }
        }

        let rawSorted = sanitizedSnapshotEvents.sorted { $0.seq < $1.seq }
        var dedupedSorted: [LioV4TurnWireEvent] = []
        var hasSequenceConflict = false
        for ev in rawSorted {
            if let last = dedupedSorted.last, last.seq == ev.seq {
                if last == ev {
                    continue
                }
                // Conflicting duplicate seq inside the same snapshot -> fail closed!
                hasSequenceConflict = true
                sequenceConflictCount += 1
                needsResync = true
                return LioV4SnapshotReconcileResult(
                    reconciledPreWindowEvents: [],
                    snapshotOverwrittenEvents: [],
                    snapshotNewlyAppliedEvents: [],
                    preWindowFailClosedTriggered: false,
                    hasSequenceConflict: true,
                    needsResync: true
                )
            }
            dedupedSorted.append(ev)
        }

        // 3. Pre-window fail-closed check (410 retention window truncation with unknown or drifted epoch).
        // P0-1 / R04: Default windowStart MUST be anchored at 1 unless the server explicitly declares
        // an authorized truncation floor (`snapshot.minRetainedSeq` or 410 `authorizedMinRetainedSeq`).
        let windowStart: Int
        if let explicitFloor = snapshot.minRetainedSeq, explicitFloor >= 1 {
            windowStart = explicitFloor
        } else if let authFloor = authorizedMinRetainedSeq, authFloor >= 1 {
            windowStart = authFloor
        } else {
            windowStart = 1
        }

        let epochDriftedOrUnknown = (lastKnownMemoryEpoch == nil)
            || !LioV4Epoch.equal(snapshot.memoryEpoch, lastKnownMemoryEpoch)

        var reconciledPreWindow: [LioV4TurnWireEvent] = []
        let triggerFailClosed = windowStart > 1 && epochDriftedOrUnknown

        if triggerFailClosed {
            for idx in appliedEvents.indices {
                let existing = appliedEvents[idx]
                guard existing.seq < windowStart else { continue }
                if existing.eventType == .receipt && !existing.tombstone {
                    let redactedReceipt = existing.asRedactedCommittedReceipt()
                    appliedEvents[idx] = redactedReceipt
                    recordRestriction(redactedReceipt)
                    reconciledPreWindow.append(redactedReceipt)
                    revocationOverwriteCount += 1
                } else if !existing.tombstone {
                    let tomb = existing.asFailClosedTombstone()
                    appliedEvents[idx] = tomb
                    recordRestriction(tomb)
                    reconciledPreWindow.append(tomb)
                    revocationOverwriteCount += 1
                }
            }
        }

        // 4. Contiguous-prefix verification (P05 / R04): NEVER advance past unaccounted internal/leading/tail gaps!
        var contiguousEvents: [LioV4TurnWireEvent] = []
        var missingSeqs: [Int] = []
        var hasInternalGap = false

        if dedupedSorted.isEmpty {
            if snapshot.lastSeq > lastAppliedSeq {
                hasInternalGap = true
                let startGap = max(windowStart, lastAppliedSeq + 1)
                if startGap <= snapshot.lastSeq {
                    missingSeqs = Array(startGap...snapshot.lastSeq)
                }
            }
        } else {
            var expectedSeq = windowStart
            if dedupedSorted[0].seq > expectedSeq {
                // Unaccounted leading gap (e.g. [2, 3] with default windowStart=1, or [3, 4] after seq=1)!
                hasInternalGap = true
                let unappliedMissing = (expectedSeq..<dedupedSorted[0].seq).filter { appliedIndexBySeq[$0] == nil }
                missingSeqs = unappliedMissing.isEmpty ? Array(expectedSeq..<dedupedSorted[0].seq) : unappliedMissing
            } else {
                for ev in dedupedSorted {
                    if ev.seq == expectedSeq {
                        contiguousEvents.append(ev)
                        expectedSeq += 1
                    } else if ev.seq > expectedSeq {
                        hasInternalGap = true
                        missingSeqs = Array(expectedSeq..<ev.seq)
                        break
                    }
                }
                if !hasInternalGap && snapshot.lastSeq >= expectedSeq {
                    hasInternalGap = true
                    missingSeqs = Array(expectedSeq...snapshot.lastSeq)
                }
            }
        }

        // 5. Apply ONLY contiguousEvents under strict one-way restriction lattice + conflict fail-closed!
        var overwrittenFromSnapshot: [LioV4TurnWireEvent] = []
        var newlyAppliedFromSnapshot: [LioV4TurnWireEvent] = []
        var maxSafeAppliedSeq = lastAppliedSeq

        for ev in contiguousEvents {
            let incomingRank = Self.restrictionRank(ev)
            if let existingIdx = appliedIndexBySeq[ev.seq] {
                let existing = appliedEvents[existingIdx]
                let existingRank = max(
                    Self.restrictionRank(existing),
                    tombstonedSeqs.contains(ev.seq) ? 2 : (redactedSeqs.contains(ev.seq) ? 1 : 0)
                )
                if incomingRank > existingRank {
                    appliedEvents[existingIdx] = ev
                    recordRestriction(ev)
                    overwrittenFromSnapshot.append(ev)
                    revocationOverwriteCount += 1
                    if ev.eventType.isTerminal {
                        terminalReached = true
                    }
                } else if incomingRank < existingRank {
                    // NEVER allow a snapshot (even same-epoch!) to resurrect a tombstone or un-redact a receipt!
                    hasSequenceConflict = true
                    sequenceConflictCount += 1
                    break
                } else if existing != ev {
                    // Same seq + same restriction level + conflicting content -> fail closed!
                    hasSequenceConflict = true
                    sequenceConflictCount += 1
                    break
                }
                maxSafeAppliedSeq = max(maxSafeAppliedSeq, ev.seq)
            } else {
                if terminalReached {
                    break
                }
                if tombstonedSeqs.contains(ev.seq) && incomingRank < 2 {
                    hasSequenceConflict = true
                    sequenceConflictCount += 1
                    break
                }
                if redactedSeqs.contains(ev.seq) && incomingRank < 1 {
                    hasSequenceConflict = true
                    sequenceConflictCount += 1
                    break
                }
                appliedEvents.append(ev)
                recordRestriction(ev)
                newlyAppliedFromSnapshot.append(ev)
                maxSafeAppliedSeq = max(maxSafeAppliedSeq, ev.seq)
                if ev.eventType.isTerminal {
                    terminalReached = true
                }
            }
        }

        // Keep strictly sorted by seq and rebuild index map.
        appliedEvents.sort { $0.seq < $1.seq }
        appliedIndexBySeq = Dictionary(uniqueKeysWithValues: appliedEvents.enumerated().map { ($1.seq, $0) })

        // P05: Advance cursor ONLY across the verified contiguous prefix (NEVER jump over gap #2 to `snapshot.lastSeq`!).
        lastAppliedSeq = max(lastAppliedSeq, maxSafeAppliedSeq)

        // Monotonic epoch update (never regress `Int` -> `nil` or `cur` -> lower).
        if let snapEpoch = snapshot.memoryEpoch {
            lastKnownMemoryEpoch = lastKnownMemoryEpoch.map { max($0, snapEpoch) } ?? snapEpoch
        }

        let resyncRequired = hasInternalGap || hasSequenceConflict
        needsResync = resyncRequired
        missingGapSeqs = missingSeqs

        if !resyncRequired && (snapshot.status == .completed || snapshot.status == .stopped) && lastAppliedSeq >= snapshot.lastSeq {
            terminalReached = true
        }

        return LioV4SnapshotReconcileResult(
            reconciledPreWindowEvents: reconciledPreWindow,
            snapshotOverwrittenEvents: overwrittenFromSnapshot,
            snapshotNewlyAppliedEvents: newlyAppliedFromSnapshot,
            preWindowFailClosedTriggered: triggerFailClosed,
            staleEpochRejected: false,
            hasInternalGap: hasInternalGap,
            missingSeqs: missingSeqs,
            hasSequenceConflict: hasSequenceConflict,
            needsResync: resyncRequired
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

    /// Decodes a `/v2/turns` SSE wire frame and enforces closed `AnswerBlock.v2` validation + natural
    /// expiry degradation on `verified_block` payloads (#A01 P0-03 / #A02 WS3-P0-1).
    /// Any schema, tampered/omitted-schema, raw-URL, unauthorized-tool, or R11 violation fails closed
    /// to an empty tombstone so invalid blocks never reach downstream UI renderers.
    public static func decodeWireEvent(
        from frame: LioV4SSEParsedFrame,
        now: Date = Date(),
        isChinese: Bool? = nil,
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) throws -> LioV4TurnWireEvent {
        let data = Data(frame.data.utf8)
        let decoded: LioV4TurnWireEvent
        do {
            decoded = try JSONDecoder().decode(LioV4TurnWireEvent.self, from: data)
        } catch {
            throw LioV4ServerError.invalidWire("Failed to decode TurnWireEvent: \(error)")
        }
        return sanitizeWireEventAnswerBlockV2(
            decoded,
            now: now,
            isChinese: isChinese,
            authorizedTools: authorizedTools
        )
    }

    public static func sanitizeWireEventAnswerBlockV2(
        _ event: LioV4TurnWireEvent,
        now: Date = Date(),
        isChinese: Bool? = nil,
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) -> LioV4TurnWireEvent {
        guard !event.tombstone,
              event.eventType == .verifiedBlock,
              let payload = event.payload,
              LioV4AnswerBlockV2Validator.isAnswerBlockV2Candidate(payload) else {
            return event
        }
        do {
            let batch = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
                wirePayload: payload,
                now: now,
                isChinese: isChinese,
                authorizedTools: authorizedTools
            )
            return (try? LioV4TurnWireEvent(
                turnId: event.turnId,
                seq: event.seq,
                eventType: event.eventType,
                cursor: event.cursor,
                tombstone: false,
                redacted: event.redacted,
                payload: batch.toJSONValueDictionary()
            )) ?? event.asFailClosedTombstone()
        } catch {
            return event.asFailClosedTombstone()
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
/// Truncated exponential backoff with Full Jitter + `Retry-After` honoring (#A05 SRE-01).
public struct LioV4ReconnectBackoffPolicy: Equatable, Sendable {
    public let baseDelaySeconds: TimeInterval
    public let maxDelaySeconds: TimeInterval
    public let minRetryAfterSeconds: TimeInterval
    public let maxRetryAfterSeconds: TimeInterval

    public init(
        baseDelaySeconds: TimeInterval = 0.5,
        maxDelaySeconds: TimeInterval = 30.0,
        minRetryAfterSeconds: TimeInterval = 0.1,
        maxRetryAfterSeconds: TimeInterval = 60.0
    ) {
        self.baseDelaySeconds = max(0.0, baseDelaySeconds)
        self.maxDelaySeconds = max(self.baseDelaySeconds, maxDelaySeconds)
        self.minRetryAfterSeconds = max(0.0, minRetryAfterSeconds)
        self.maxRetryAfterSeconds = max(self.minRetryAfterSeconds, maxRetryAfterSeconds)
    }

    /// Computes reconnect delay for 1-based `attempt`.
    /// - When `retryAfterSeconds` is present from a 429/503 server header, honors at least the
    ///   clamped `Retry-After` value plus bounded positive jitter (preventing synchronized bursts).
    /// - Otherwise applies AWS Full Jitter over truncated exponential backoff:
    ///   `randomUnit() * min(maxDelaySeconds, baseDelaySeconds * 2^(attempt - 1))`.
    public func delaySeconds(
        attempt: Int,
        retryAfterSeconds: TimeInterval? = nil,
        randomUnit: () -> Double
    ) -> TimeInterval {
        let u = min(1.0, max(0.0, randomUnit()))
        if let rawRetryAfter = retryAfterSeconds, rawRetryAfter.isFinite, rawRetryAfter > 0 {
            let clamped = min(maxRetryAfterSeconds, max(minRetryAfterSeconds, rawRetryAfter))
            let spread = min(1.0, clamped * 0.25)
            return min(maxRetryAfterSeconds, clamped + spread * u)
        }
        let exponent = Double(max(0, min(attempt - 1, 16)))
        let ceiling = min(maxDelaySeconds, baseDelaySeconds * pow(2.0, exponent))
        return ceiling * u
    }
}

/// + per-chunk dynamic view-generation anti-hijacking + monotonic `T_useful` metrics.
public final class LioV4SSEClient: Sendable {
    private let transport: any LioV4SSETransport
    private let clock: any LioV4MonotonicClock
    private let maxReconnectAttempts: Int
    private let backoffPolicy: LioV4ReconnectBackoffPolicy
    private let sleepFn: @Sendable (TimeInterval) async throws -> Void
    private let randomUnit: @Sendable () -> Double

    public init(
        transport: any LioV4SSETransport,
        clock: any LioV4MonotonicClock = LioV4ContinuousMonotonicClock(),
        maxReconnectAttempts: Int = 5,
        backoffPolicy: LioV4ReconnectBackoffPolicy = LioV4ReconnectBackoffPolicy(),
        sleep: (@Sendable (TimeInterval) async throws -> Void)? = nil,
        randomUnit: @escaping @Sendable () -> Double = { Double.random(in: 0.0...1.0) }
    ) {
        self.transport = transport
        self.clock = clock
        self.maxReconnectAttempts = max(0, maxReconnectAttempts)
        self.backoffPolicy = backoffPolicy
        self.sleepFn = sleep ?? { seconds in
            guard seconds > 0 else { return }
            let nanos = UInt64(min(seconds, 3600.0) * 1_000_000_000.0)
            try await Task.sleep(nanoseconds: nanos)
        }
        self.randomUnit = randomUnit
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
        var pendingRetryAfter: TimeInterval? = nil
        while !reconciler.terminalReached {
            try Task.checkCancellation()
            if attempt > 0 {
                // #A05 SRE-01: truncated exponential backoff + Full Jitter (or server Retry-After)
                // before EVERY reconnect attempt to prevent reconnect storms.
                let delay = backoffPolicy.delaySeconds(
                    attempt: attempt,
                    retryAfterSeconds: pendingRetryAfter,
                    randomUnit: randomUnit
                )
                pendingRetryAfter = nil
                do {
                    try await sleepFn(delay)
                } catch is CancellationError {
                    throw LioV4ServerError.cancelled
                }
                try Task.checkCancellation()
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
            } catch LioV4ServerError.cursorExpired(let minRetainedSeq, _) {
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
                let snapResult = reconciler.applyAuthorizedSnapshot(
                    snapshot,
                    authorizedMinRetainedSeq: minRetainedSeq >= 1 ? minRetainedSeq : nil
                )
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
                case .rateLimited(let retryAfter), .serviceUnavailable(let retryAfter):
                    pendingRetryAfter = retryAfter
                    attempt += 1
                    if attempt > maxReconnectAttempts {
                        throw serverErr
                    }
                case .networkFailure, .permitTimeout:
                    pendingRetryAfter = nil
                    attempt += 1
                    if attempt > maxReconnectAttempts {
                        throw serverErr
                    }
                default:
                    throw serverErr
                }
            } catch {
                pendingRetryAfter = nil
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
    private let answerBlockNow: (@Sendable () -> Date)?
    private let answerBlockIsChinese: Bool?
    private let answerBlockAuthorizedTools: Set<LioV4AnswerBlockV2Tool>?

    public init(
        baseURL: URL,
        session: URLSession = .shared,
        bearerProvider: @escaping @Sendable () async throws -> String,
        answerBlockNow: (@Sendable () -> Date)? = nil,
        answerBlockIsChinese: Bool? = nil,
        answerBlockAuthorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) {
        self.baseURL = baseURL
        self.session = session
        self.bearerProvider = bearerProvider
        self.answerBlockNow = answerBlockNow
        self.answerBlockIsChinese = answerBlockIsChinese
        self.answerBlockAuthorizedTools = answerBlockAuthorizedTools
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
            throw Self.mapHTTPError(statusCode: http.statusCode, data: data, headers: http.allHeaderFields)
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
            throw Self.mapHTTPError(statusCode: http.statusCode, data: errData, headers: http.allHeaderFields)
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
                            let wire = try LioV4SSELineParser.decodeWireEvent(
                                from: frame,
                                now: self.answerBlockNow?() ?? Date(),
                                isChinese: self.answerBlockIsChinese,
                                authorizedTools: self.answerBlockAuthorizedTools
                            )
                            continuation.yield(wire)
                        }
                    }
                    for frame in byteDecoder.finish() {
                        let wire = try LioV4SSELineParser.decodeWireEvent(
                            from: frame,
                            now: self.answerBlockNow?() ?? Date(),
                            isChinese: self.answerBlockIsChinese,
                            authorizedTools: self.answerBlockAuthorizedTools
                        )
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
            throw Self.mapHTTPError(statusCode: http.statusCode, data: data, headers: http.allHeaderFields)
        }
        let decoded = try JSONDecoder().decode(LioV4TurnSnapshotResponse.self, from: data)
        let evalNow = self.answerBlockNow?() ?? Date()
        let sanitizedEvents = decoded.events.map {
            LioV4SSELineParser.sanitizeWireEventAnswerBlockV2(
                $0,
                now: evalNow,
                isChinese: self.answerBlockIsChinese,
                authorizedTools: self.answerBlockAuthorizedTools
            )
        }
        return LioV4TurnSnapshotResponse(
            turnId: decoded.turnId,
            runRef: decoded.runRef,
            episodeId: decoded.episodeId,
            status: decoded.status,
            lastSeq: decoded.lastSeq,
            minRetainedSeq: decoded.minRetainedSeq,
            memoryEpoch: decoded.memoryEpoch,
            events: sanitizedEvents,
            timing: decoded.timing
        )
    }

    /// Parse HTTP `Retry-After` header (delta-seconds or RFC 7231 IMF-fixdate), clamped to `[0.1, maxSeconds]`.
    public static func parseRetryAfter(
        headers: [AnyHashable: Any],
        now: Date = Date(),
        maxSeconds: TimeInterval = 60.0
    ) -> TimeInterval? {
        var rawValue: String? = nil
        for (key, value) in headers {
            if String(describing: key).lowercased() == "retry-after" {
                rawValue = String(describing: value).trimmingCharacters(in: .whitespacesAndNewlines)
                break
            }
        }
        guard let raw = rawValue, !raw.isEmpty else { return nil }
        if let delta = Double(raw), delta.isFinite, delta > 0 {
            return min(maxSeconds, max(0.1, delta))
        }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        for format in [
            "EEE, dd MMM yyyy HH:mm:ss zzz",
            "EEEE, dd-MMM-yy HH:mm:ss zzz",
            "EEE MMM d HH:mm:ss yyyy"
        ] {
            formatter.dateFormat = format
            if let targetDate = formatter.date(from: raw) {
                let delta = targetDate.timeIntervalSince(now)
                if delta.isFinite, delta > 0 {
                    return min(maxSeconds, max(0.1, delta))
                }
                return nil
            }
        }
        return nil
    }

    public static func mapHTTPError(
        statusCode: Int,
        data: Data,
        headers: [AnyHashable: Any] = [:],
        now: Date = Date()
    ) -> LioV4ServerError {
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
        let retryAfter = parseRetryAfter(headers: headers, now: now)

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
        case 429:
            return .rateLimited(retryAfterSeconds: retryAfter)
        case 503:
            if code == "SERVICE_FAIL_CLOSED" {
                return .serviceFailClosed
            }
            if code == "USER_BUSY" || retryAfter != nil {
                return .serviceUnavailable(retryAfterSeconds: retryAfter)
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
