package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import java.io.IOException
import java.time.Instant

/**
 * Fail-safe structured-block wire extractor bridging backend `lio_blocks:` (`blocks.1`) and
 * `lio_answer_block_v2:` (`AnswerBlock.v2`) payloads into strongly-typed Android models.
 *
 * Security & graceful-degradation invariants:
 * - Every extracted payload passes strict closed validation ([LioBlocks1Parser] /
 *   [AnswerBlockV2Validator.decodeAndValidateDegradingExpired]) including ADR-0018 R11
 *   official-exclusive zero-commission gates and expired card degradation.
 * - Malformed, tampered, or policy-violating structured payloads degrade cleanly to `null`
 *   so plain-text answers and valid sibling blocks are never lost or crashed.
 */
object LioV4WireBlockExtractor {
    const val ANSWER_BLOCK_V2_EFFECT_PREFIX = "lio_answer_block_v2:"
    private const val MAX_EFFECT_SCAN = 64

    fun extractBlocks1(raw: JsonElement?): LioBlocks1Payload? {
        if (raw == null || raw.isJsonNull) return null
        val parsed = when {
            raw.isJsonPrimitive && raw.asJsonPrimitive.isString -> {
                val text = raw.asString
                if (text.startsWith(LioBlocks1Constants.EFFECT_PREFIX)) {
                    LioBlocks1Parser.fromEffect(text)
                } else {
                    LioBlocks1Parser.parsePayload(text)
                }
            }
            raw.isJsonObject -> LioBlocks1Parser.parsePayload(raw.toString())
            else -> null
        }
        return parsed?.takeIf {
            it.version == LioBlocks1Constants.PROTOCOL_VERSION && it.blocks.isNotEmpty()
        }
    }

    fun extractAnswerBlockV2(
        raw: JsonElement?,
        locale: G2CLocale = G2CLocale.EN,
        now: Instant = Instant.now(),
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): AnswerBlockV2Batch? {
        if (raw == null || raw.isJsonNull) return null
        val jsonText = when {
            raw.isJsonPrimitive && raw.asJsonPrimitive.isString -> {
                val text = raw.asString
                if (text.startsWith(ANSWER_BLOCK_V2_EFFECT_PREFIX)) {
                    text.removePrefix(ANSWER_BLOCK_V2_EFFECT_PREFIX)
                } else {
                    text
                }
            }
            raw.isJsonObject -> raw.toString()
            else -> return null
        }
        if (jsonText.isBlank()) return null
        val bytes = jsonText.toByteArray(Charsets.UTF_8)
        return try {
            AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
                bytes = bytes,
                now = now,
                locale = locale,
                authorizedTools = authorizedTools,
            )
        } catch (_: AnswerBlockV2ValidationException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }
    }

    /**
     * Scans a run's effect list (`effects`) in order; following backend `lio_dialogue_routes.py`
     * semantics, the last valid `lio_blocks:` and last valid `lio_answer_block_v2:` effect win.
     */
    fun extractFromEffects(
        effects: JsonElement?,
        locale: G2CLocale = G2CLocale.EN,
        now: Instant = Instant.now(),
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): Pair<LioBlocks1Payload?, AnswerBlockV2Batch?> {
        if (effects == null || !effects.isJsonArray) return null to null
        var blocks1: LioBlocks1Payload? = null
        var answerV2: AnswerBlockV2Batch? = null
        var scanned = 0
        for (item in effects.asJsonArray) {
            if (scanned >= MAX_EFFECT_SCAN) break
            scanned++
            if (!item.isJsonPrimitive || !item.asJsonPrimitive.isString) continue
            val raw = item.asString
            when {
                raw.startsWith(LioBlocks1Constants.EFFECT_PREFIX) -> {
                    LioBlocks1Parser.fromEffect(raw)?.let { blocks1 = it }
                }
                raw.startsWith(ANSWER_BLOCK_V2_EFFECT_PREFIX) -> {
                    extractAnswerBlockV2(item, locale = locale, now = now, authorizedTools = authorizedTools)
                        ?.let { answerV2 = it }
                }
            }
        }
        return blocks1 to answerV2
    }

    fun extractFromMessageObject(
        row: JsonObject,
        locale: G2CLocale = G2CLocale.EN,
        now: Instant = Instant.now(),
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): Pair<LioBlocks1Payload?, AnswerBlockV2Batch?> {
        val (effectBlocks1, effectV2) = extractFromEffects(
            effects = row.get("effects"),
            locale = locale,
            now = now,
            authorizedTools = authorizedTools,
        )
        val blocks1 = extractBlocks1(row.get("blocks"))
            ?: extractBlocks1(row.get("lio_blocks"))
            ?: effectBlocks1
        val answerV2 = extractAnswerBlockV2(row.get("answer_blocks_v2"), locale, now, authorizedTools)
            ?: extractAnswerBlockV2(row.get("answer_block_v2"), locale, now, authorizedTools)
            ?: effectV2
        return blocks1 to answerV2
    }

    fun extractFromTurnEvent(
        event: LioV4TurnWireEvent,
        locale: G2CLocale = G2CLocale.EN,
        now: Instant = Instant.now(),
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): Pair<LioBlocks1Payload?, AnswerBlockV2Batch?> {
        if (event.tombstone || event.redacted) return null to null
        if (event.eventType != LioV4TurnEventType.VERIFIED_BLOCK && event.eventType != LioV4TurnEventType.PROPOSAL) {
            return null to null
        }
        val payload = event.payload ?: return null to null
        val schemaVal = payload.get("schema")
            ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val answerV2 = if (schemaVal == AnswerBlockV2Identity.SCHEMA_VERSION) {
            extractAnswerBlockV2(payload, locale, now, authorizedTools)
        } else {
            extractAnswerBlockV2(payload.get("answer_block_v2"), locale, now, authorizedTools)
                ?: extractAnswerBlockV2(payload.get("answer_blocks_v2"), locale, now, authorizedTools)
                ?: extractAnswerBlockV2(payload.get("lio_answer_block_v2"), locale, now, authorizedTools)
        }
        val versionVal = payload.get("version")
            ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val blocks1 = if (versionVal == LioBlocks1Constants.PROTOCOL_VERSION) {
            extractBlocks1(payload)
        } else {
            extractBlocks1(payload.get("blocks1"))
                ?: extractBlocks1(payload.get("lio_blocks"))
                ?: extractBlocks1(payload.get("blocks_payload"))
        }
        return blocks1 to answerV2
    }

    private const val CANDIDATE_MAX_DEPTH = 8
    private val UUID_LOWER_RE = Regex("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
    private val ENVELOPE_CANDIDATE_KEYS: Set<String> = setOf(
        "schema",
        "batch_id",
        "view_ref",
        "projection_id",
        "authority_ref",
        "blocks",
        "answer_block_v2",
        "answer_blocks_v2",
        "lio_answer_block_v2",
    )
    private val BLOCK_HINT_KEYS: Set<String> = setOf(
        "kind",
        "runs",
        "place",
        "places",
        "draft_ref",
        "proposal_ref",
        "entries",
        "widget",
        "snapshot_ref",
        "evidence_ref",
        "target_ref",
        "policy_ref",
        "offer_ref",
        "cancellation_ref",
        "seller",
        "mor",
    )
    private val ALL_BLOCK_KINDS_LOWER: Set<String> = setOf(
        "prose",
        "place_card",
        "place_carousel",
        "trip_draft_card",
        "trip_diff_card",
        "tool_action_strip",
        "inline_widget",
        "verified_link_card",
        "commerce_action_card",
    )

    private fun isCandidateNode(element: JsonElement?, depth: Int): Boolean {
        if (element == null || element.isJsonNull || depth > CANDIDATE_MAX_DEPTH) return false
        return when {
            element.isJsonPrimitive && element.asJsonPrimitive.isString ->
                element.asString.trim().lowercase() == "answerblock.v2"
            element.isJsonObject -> {
                val obj = element.asJsonObject
                val normKeys = mutableSetOf<String>()
                for (rawKey in obj.keySet()) {
                    val norm = rawKey.trim().lowercase()
                    if (norm in ENVELOPE_CANDIDATE_KEYS) return true
                    normKeys.add(norm)
                }
                if ("block_id" in normKeys) {
                    if (depth > 0 || !obj.has("block_id") || normKeys.any { it in BLOCK_HINT_KEYS }) {
                        return true
                    }
                    val bid = obj.get("block_id")
                    if (bid != null && bid.isJsonPrimitive && bid.asJsonPrimitive.isString) {
                        if (UUID_LOWER_RE.matches(bid.asString.trim().lowercase())) return true
                    }
                }
                for (rawKey in obj.keySet()) {
                    val child = obj.get(rawKey)
                    if (rawKey.trim().lowercase() == "kind" &&
                        child != null && child.isJsonPrimitive && child.asJsonPrimitive.isString
                    ) {
                        if (child.asString.trim().lowercase() in ALL_BLOCK_KINDS_LOWER) return true
                    }
                    if (isCandidateNode(child, depth + 1)) return true
                }
                false
            }
            element.isJsonArray -> element.asJsonArray.any { isCandidateNode(it, depth + 1) }
            else -> false
        }
    }

    /**
     * 1:1 Kotlin port of iOS `LioV4AnswerBlockV2Validator.isAnswerBlockV2Candidate` & backend
     * `is_answer_block_v2_candidate`: recursively inspects up to depth 8 for normalized envelope
     * keys, closed block `kind` values, nested/UUID/tampered `block_id`, or `"answerblock.v2"` markers.
     */
    internal fun looksLikeAnswerBlockV2Candidate(payload: JsonObject?): Boolean {
        if (payload == null) return false
        return isCandidateNode(payload, depth = 0)
    }

    /**
     * True ONLY for a genuine `blocks.1` payload (`{"version":"blocks.1","blocks":[...]}`) whose
     * elements carry zero `AnswerBlock.v2` markers, preventing accidental tombstoning of valid `blocks.1`.
     */
    internal fun isPureValidBlocks1Payload(payload: JsonObject?): Boolean {
        if (payload == null) return false
        if (payload.keySet() != setOf("version", "blocks")) return false
        val ver = payload.get("version")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (ver != LioBlocks1Constants.PROTOCOL_VERSION) return false
        val arr = payload.get("blocks")?.takeIf { it.isJsonArray }?.asJsonArray ?: return false
        if (arr.any { isCandidateNode(it, depth = 1) }) return false
        return extractBlocks1(payload) != null
    }
}

data class LioV4CursorIngestResult(
    val newlyApplied: List<LioV4TurnWireEvent> = emptyList(),
    val overwrittenEvents: List<LioV4TurnWireEvent> = emptyList(),
    val wasDuplicate: Boolean = false,
    val wasBufferedOutOfOrder: Boolean = false,
    val wasConflict: Boolean = false,
    val wasResurrectionBlocked: Boolean = false,
)

data class LioV4SnapshotReconcileResult(
    val reconciledPreWindowEvents: List<LioV4TurnWireEvent>,
    val snapshotOverwrittenEvents: List<LioV4TurnWireEvent>,
    val snapshotNewlyAppliedEvents: List<LioV4TurnWireEvent>,
    val preWindowFailClosedTriggered: Boolean,
    val staleEpochRejected: Boolean = false,
    val hasInternalGap: Boolean = false,
    val missingSeqs: List<Int> = emptyList(),
    val hasSequenceConflict: Boolean = false,
    val needsResync: Boolean = false,
) {
    val snapshotAppliedOrUpdated: List<LioV4TurnWireEvent>
        get() = snapshotOverwrittenEvents + snapshotNewlyAppliedEvents
}

/**
 * Strict ordered SSE v2 cursor reconciler (1:1 Kotlin port of iOS `LioV4CursorReconciler`
 * & backend `CursorStreamReconciler`):
 * 1. Strictly monotonic `lastKnownMemoryEpoch: Int?` (`null` distinct from `0`).
 * 2. Strict one-way privacy restriction lattice per `seq` (`normal < redacted < tombstone`):
 *    tombstones and redactions can NEVER be resurrected to plaintext.
 * 3. Contiguous-prefix cursor advancement: snapshots with internal gaps (e.g. `[1, 3]`)
 *    advance ONLY across the contiguous prefix (`1`) and flag `needsResync = true`.
 * 4. Same-seq content conflicts fail closed without overwriting or re-triggering actions.
 * 5. Closed `AnswerBlock.v2` inbound gate tombstones tampered/R11-violating payloads fail-closed.
 */
class LioV4CursorReconciler(
    val turnId: String,
    initialMemoryEpoch: Int? = null,
    private val locale: G2CLocale = G2CLocale.EN,
    private val now: () -> Instant = Instant::now,
    private val authorizedTools: Set<AnswerBlockV2Tool>? = null,
) {
    var lastKnownMemoryEpoch: Int? = initialMemoryEpoch
        private set
    var lastAppliedSeq: Int = 0
        private set
    private val appliedMutable = mutableListOf<LioV4TurnWireEvent>()
    val appliedEvents: List<LioV4TurnWireEvent> get() = appliedMutable.toList()
    private val appliedIndexBySeq = mutableMapOf<Int, Int>()
    private val buffered = mutableMapOf<Int, LioV4TurnWireEvent>()
    private val tombstonedSeqs = mutableSetOf<Int>()
    private val redactedSeqs = mutableSetOf<Int>()
    var terminalReached: Boolean = false
        private set
    var duplicateCount: Int = 0
        private set
    var outOfOrderCount: Int = 0
        private set
    var revocationOverwriteCount: Int = 0
        private set
    var staleEpochRejectedCount: Int = 0
        private set
    var sequenceConflictCount: Int = 0
        private set
    var needsResync: Boolean = false
        private set
    var missingGapSeqs: List<Int> = emptyList()
        private set

    val resumeAfterSeq: Int get() = lastAppliedSeq
    val resumeLastEventIdHeader: String? get() = if (lastAppliedSeq > 0) "seq:$lastAppliedSeq" else null
    val pendingBufferedSeqs: List<Int> get() = buffered.keys.sorted()

    private fun restrictionRank(event: LioV4TurnWireEvent): Int = when {
        event.tombstone -> 2
        event.redacted -> 1
        else -> 0
    }

    private fun isEpochRegression(current: Int?, incoming: Int?): Boolean {
        if (current == null) return false
        if (incoming == null) return true
        return incoming < current
    }

    private fun recordRestriction(event: LioV4TurnWireEvent) {
        if (event.tombstone) {
            tombstonedSeqs.add(event.seq)
            redactedSeqs.remove(event.seq)
        } else if (event.redacted) {
            redactedSeqs.add(event.seq)
        }
    }

    private fun asFailClosedTombstone(event: LioV4TurnWireEvent): LioV4TurnWireEvent =
        LioV4TurnWireEvent(
            turnId = event.turnId,
            seq = event.seq,
            eventType = event.eventType,
            cursor = event.cursor,
            tombstone = true,
            redacted = false,
            payload = null,
        )

    private fun asRedactedCommittedReceipt(event: LioV4TurnWireEvent): LioV4TurnWireEvent =
        LioV4TurnWireEvent(
            turnId = event.turnId,
            seq = event.seq,
            eventType = LioV4TurnEventType.RECEIPT,
            cursor = event.cursor,
            tombstone = false,
            redacted = true,
            payload = LioV4TurnWireEvent.sanitizeRedactedReceiptPayload(event.payload),
        )

    /** Fail-closed inbound AnswerBlock.v2 gate: tampered or R11-violating v2 candidates on VERIFIED_BLOCK or PROPOSAL become tombstones. */
    private fun sanitizeIncomingEvent(event: LioV4TurnWireEvent, evalNow: Instant): LioV4TurnWireEvent {
        if (event.tombstone || event.redacted) return event
        val isBlockCarrier = event.eventType == LioV4TurnEventType.VERIFIED_BLOCK ||
            event.eventType == LioV4TurnEventType.PROPOSAL
        if (isBlockCarrier &&
            LioV4WireBlockExtractor.looksLikeAnswerBlockV2Candidate(event.payload) &&
            !LioV4WireBlockExtractor.isPureValidBlocks1Payload(event.payload)
        ) {
            val (_, v2) = LioV4WireBlockExtractor.extractFromTurnEvent(
                event = event,
                locale = locale,
                now = evalNow,
                authorizedTools = authorizedTools,
            )
            if (v2 == null) {
                return asFailClosedTombstone(event)
            }
        }
        return event
    }

    /** Clears stale out-of-order buffered frames prior to SSE reconnect. */
    fun prepareForReconnect() {
        buffered.clear()
    }

    fun ingest(rawEvent: LioV4TurnWireEvent): LioV4CursorIngestResult {
        if (rawEvent.turnId != turnId) return LioV4CursorIngestResult()
        val event = sanitizeIncomingEvent(rawEvent, now())
        val incomingRank = restrictionRank(event)

        val existingIdx = appliedIndexBySeq[event.seq]
        if (existingIdx != null) {
            val existing = appliedMutable[existingIdx]
            val existingRank = maxOf(
                restrictionRank(existing),
                if (event.seq in tombstonedSeqs) 2 else if (event.seq in redactedSeqs) 1 else 0,
            )
            if (incomingRank > existingRank) {
                appliedMutable[existingIdx] = event
                recordRestriction(event)
                revocationOverwriteCount++
                if (event.eventType.isTerminal) terminalReached = true
                return LioV4CursorIngestResult(overwrittenEvents = listOf(event))
            }
            if (incomingRank < existingRank) {
                sequenceConflictCount++
                needsResync = true
                return LioV4CursorIngestResult(wasConflict = true, wasResurrectionBlocked = true)
            }
            if (existing == event) {
                duplicateCount++
                return LioV4CursorIngestResult(wasDuplicate = true)
            }
            sequenceConflictCount++
            needsResync = true
            return LioV4CursorIngestResult(wasConflict = true)
        }

        val existingBuf = buffered[event.seq]
        if (existingBuf != null) {
            val existingRank = maxOf(
                restrictionRank(existingBuf),
                if (event.seq in tombstonedSeqs) 2 else if (event.seq in redactedSeqs) 1 else 0,
            )
            if (incomingRank > existingRank) {
                buffered[event.seq] = event
                recordRestriction(event)
                revocationOverwriteCount++
                return LioV4CursorIngestResult(wasBufferedOutOfOrder = true)
            }
            if (incomingRank < existingRank) {
                sequenceConflictCount++
                needsResync = true
                return LioV4CursorIngestResult(wasConflict = true, wasResurrectionBlocked = true)
            }
            if (existingBuf == event) {
                duplicateCount++
                return LioV4CursorIngestResult(wasDuplicate = true)
            }
            sequenceConflictCount++
            needsResync = true
            return LioV4CursorIngestResult(wasConflict = true)
        }

        if (event.seq in tombstonedSeqs && incomingRank < 2) {
            sequenceConflictCount++
            needsResync = true
            return LioV4CursorIngestResult(wasConflict = true, wasResurrectionBlocked = true)
        }
        if (event.seq in redactedSeqs && incomingRank < 1) {
            sequenceConflictCount++
            needsResync = true
            return LioV4CursorIngestResult(wasConflict = true, wasResurrectionBlocked = true)
        }
        if (terminalReached || event.seq <= lastAppliedSeq) {
            duplicateCount++
            return LioV4CursorIngestResult(wasDuplicate = true)
        }
        if (event.seq > lastAppliedSeq + 1) {
            outOfOrderCount++
            buffered[event.seq] = event
            recordRestriction(event)
            return LioV4CursorIngestResult(wasBufferedOutOfOrder = true)
        }

        buffered[event.seq] = event
        val newlyApplied = mutableListOf<LioV4TurnWireEvent>()
        while (true) {
            val next = buffered.remove(lastAppliedSeq + 1) ?: break
            if (terminalReached) {
                buffered.clear()
                break
            }
            val idx = appliedMutable.size
            appliedMutable.add(next)
            appliedIndexBySeq[next.seq] = idx
            recordRestriction(next)
            lastAppliedSeq = next.seq
            newlyApplied.add(next)
            if (next.eventType.isTerminal) {
                terminalReached = true
                buffered.clear()
                break
            }
        }
        return LioV4CursorIngestResult(newlyApplied = newlyApplied)
    }

    fun applyAuthorizedSnapshot(
        snapshot: LioV4TurnSnapshot,
        authorizedMinRetainedSeq: Int? = null,
    ): LioV4SnapshotReconcileResult {
        if (snapshot.turnId != turnId) {
            return LioV4SnapshotReconcileResult(emptyList(), emptyList(), emptyList(), false)
        }
        if (isEpochRegression(lastKnownMemoryEpoch, snapshot.memoryEpoch)) {
            staleEpochRejectedCount++
            return LioV4SnapshotReconcileResult(
                reconciledPreWindowEvents = emptyList(),
                snapshotOverwrittenEvents = emptyList(),
                snapshotNewlyAppliedEvents = emptyList(),
                preWindowFailClosedTriggered = false,
                staleEpochRejected = true,
            )
        }

        buffered.clear()
        val evalNow = now()
        val sanitized = snapshot.events.map { sanitizeIncomingEvent(it, evalNow) }
        for (ev in sanitized) {
            if (ev.turnId.isNotEmpty() && ev.turnId != turnId) {
                sequenceConflictCount++
                needsResync = true
                return LioV4SnapshotReconcileResult(
                    reconciledPreWindowEvents = emptyList(),
                    snapshotOverwrittenEvents = emptyList(),
                    snapshotNewlyAppliedEvents = emptyList(),
                    preWindowFailClosedTriggered = false,
                    hasSequenceConflict = true,
                    needsResync = true,
                )
            }
        }

        val rawSorted = sanitized.sortedBy { it.seq }
        val dedupedSorted = mutableListOf<LioV4TurnWireEvent>()
        var hasSequenceConflict = false
        for (ev in rawSorted) {
            val last = dedupedSorted.lastOrNull()
            if (last != null && last.seq == ev.seq) {
                if (last == ev) continue
                sequenceConflictCount++
                needsResync = true
                return LioV4SnapshotReconcileResult(
                    reconciledPreWindowEvents = emptyList(),
                    snapshotOverwrittenEvents = emptyList(),
                    snapshotNewlyAppliedEvents = emptyList(),
                    preWindowFailClosedTriggered = false,
                    hasSequenceConflict = true,
                    needsResync = true,
                )
            }
            dedupedSorted.add(ev)
        }

        val snapMinRetained = snapshot.minRetainedSeq
        val windowStart = when {
            snapMinRetained != null && snapMinRetained >= 1 -> snapMinRetained
            authorizedMinRetainedSeq != null && authorizedMinRetainedSeq >= 1 -> authorizedMinRetainedSeq
            else -> 1
        }
        val epochDriftedOrUnknown = (lastKnownMemoryEpoch == null) ||
            !LioV4HandleValidator.epochEqual(snapshot.memoryEpoch, lastKnownMemoryEpoch)
        val triggerFailClosed = windowStart > 1 && epochDriftedOrUnknown
        val reconciledPreWindow = mutableListOf<LioV4TurnWireEvent>()

        if (triggerFailClosed) {
            for (idx in appliedMutable.indices) {
                val existing = appliedMutable[idx]
                if (existing.seq >= windowStart) continue
                if (existing.eventType == LioV4TurnEventType.RECEIPT && !existing.tombstone) {
                    val redactedReceipt = asRedactedCommittedReceipt(existing)
                    appliedMutable[idx] = redactedReceipt
                    recordRestriction(redactedReceipt)
                    reconciledPreWindow.add(redactedReceipt)
                    revocationOverwriteCount++
                } else if (!existing.tombstone) {
                    val tomb = asFailClosedTombstone(existing)
                    appliedMutable[idx] = tomb
                    recordRestriction(tomb)
                    reconciledPreWindow.add(tomb)
                    revocationOverwriteCount++
                }
            }
        }

        val contiguousEvents = mutableListOf<LioV4TurnWireEvent>()
        var missingSeqs = emptyList<Int>()
        var hasInternalGap = false

        if (dedupedSorted.isEmpty()) {
            if (snapshot.lastSeq > lastAppliedSeq) {
                hasInternalGap = true
                val startGap = maxOf(windowStart, lastAppliedSeq + 1)
                if (startGap <= snapshot.lastSeq) {
                    missingSeqs = (startGap..snapshot.lastSeq).toList()
                }
            }
        } else {
            var expectedSeq = windowStart
            if (dedupedSorted.first().seq > expectedSeq) {
                hasInternalGap = true
                val range = (expectedSeq until dedupedSorted.first().seq).toList()
                val unappliedMissing = range.filter { it !in appliedIndexBySeq }
                missingSeqs = if (unappliedMissing.isEmpty()) range else unappliedMissing
            } else {
                for (ev in dedupedSorted) {
                    if (ev.seq == expectedSeq) {
                        contiguousEvents.add(ev)
                        expectedSeq++
                    } else if (ev.seq > expectedSeq) {
                        hasInternalGap = true
                        missingSeqs = (expectedSeq until ev.seq).toList()
                        break
                    }
                }
                if (!hasInternalGap && snapshot.lastSeq >= expectedSeq) {
                    hasInternalGap = true
                    missingSeqs = (expectedSeq..snapshot.lastSeq).toList()
                }
            }
        }

        val overwrittenFromSnapshot = mutableListOf<LioV4TurnWireEvent>()
        val newlyAppliedFromSnapshot = mutableListOf<LioV4TurnWireEvent>()
        var maxSafeAppliedSeq = lastAppliedSeq

        for (ev in contiguousEvents) {
            val incomingRank = restrictionRank(ev)
            val existingIdx = appliedIndexBySeq[ev.seq]
            if (existingIdx != null) {
                val existing = appliedMutable[existingIdx]
                val existingRank = maxOf(
                    restrictionRank(existing),
                    if (ev.seq in tombstonedSeqs) 2 else if (ev.seq in redactedSeqs) 1 else 0,
                )
                if (incomingRank > existingRank) {
                    appliedMutable[existingIdx] = ev
                    recordRestriction(ev)
                    overwrittenFromSnapshot.add(ev)
                    revocationOverwriteCount++
                    if (ev.eventType.isTerminal) terminalReached = true
                } else if (incomingRank < existingRank) {
                    hasSequenceConflict = true
                    sequenceConflictCount++
                    break
                } else if (existing != ev) {
                    hasSequenceConflict = true
                    sequenceConflictCount++
                    break
                }
                maxSafeAppliedSeq = maxOf(maxSafeAppliedSeq, ev.seq)
            } else {
                if (terminalReached) break
                if (ev.seq in tombstonedSeqs && incomingRank < 2) {
                    hasSequenceConflict = true
                    sequenceConflictCount++
                    break
                }
                if (ev.seq in redactedSeqs && incomingRank < 1) {
                    hasSequenceConflict = true
                    sequenceConflictCount++
                    break
                }
                appliedMutable.add(ev)
                recordRestriction(ev)
                newlyAppliedFromSnapshot.add(ev)
                maxSafeAppliedSeq = maxOf(maxSafeAppliedSeq, ev.seq)
                if (ev.eventType.isTerminal) terminalReached = true
            }
        }

        appliedMutable.sortBy { it.seq }
        appliedIndexBySeq.clear()
        appliedMutable.forEachIndexed { index, ev -> appliedIndexBySeq[ev.seq] = index }
        lastAppliedSeq = maxOf(lastAppliedSeq, maxSafeAppliedSeq)

        val snapEpoch = snapshot.memoryEpoch
        if (snapEpoch != null) {
            lastKnownMemoryEpoch = lastKnownMemoryEpoch?.let { maxOf(it, snapEpoch) } ?: snapEpoch
        }

        val resyncRequired = hasInternalGap || hasSequenceConflict
        needsResync = resyncRequired
        missingGapSeqs = missingSeqs
        if (!resyncRequired &&
            (snapshot.status == LioV4TurnStatus.COMPLETED || snapshot.status == LioV4TurnStatus.STOPPED) &&
            lastAppliedSeq >= snapshot.lastSeq
        ) {
            terminalReached = true
        }

        return LioV4SnapshotReconcileResult(
            reconciledPreWindowEvents = reconciledPreWindow,
            snapshotOverwrittenEvents = overwrittenFromSnapshot,
            snapshotNewlyAppliedEvents = newlyAppliedFromSnapshot,
            preWindowFailClosedTriggered = triggerFailClosed,
            staleEpochRejected = false,
            hasInternalGap = hasInternalGap,
            missingSeqs = missingSeqs,
            hasSequenceConflict = hasSequenceConflict,
            needsResync = resyncRequired,
        )
    }

    /** Extracts the latest valid `blocks.1` and `AnswerBlock.v2` payloads from reconciled non-tombstoned events. */
    fun latestStructuredBlocks(evalNow: Instant = now()): Pair<LioBlocks1Payload?, AnswerBlockV2Batch?> {
        var blocks1: LioBlocks1Payload? = null
        var answerV2: AnswerBlockV2Batch? = null
        for (ev in appliedMutable) {
            val (b1, v2) = LioV4WireBlockExtractor.extractFromTurnEvent(
                event = ev,
                locale = locale,
                now = evalNow,
                authorizedTools = authorizedTools,
            )
            if (b1 != null) blocks1 = b1
            if (v2 != null) answerV2 = v2
        }
        return blocks1 to answerV2
    }
}

enum class LioV4DegradationReason {
    NONE,
    UNSUPPORTED_FALLBACK_TO_LEGACY,
    SESSION_EXPIRED,
    RATE_LIMITED,
    OFFLINE,
    UNAVAILABLE,
    INVALID_PAYLOAD,
    NEEDS_RESYNC,
}

data class LioV4TurnExecutionOutcome(
    val turnId: String?,
    val status: LioV4TurnStatus?,
    val appliedEvents: List<LioV4TurnWireEvent>,
    val blocks1: LioBlocks1Payload?,
    val answerBlocksV2: AnswerBlockV2Batch?,
    val metrics: LioV4TurnMetrics?,
    val degradation: LioV4DegradationReason = LioV4DegradationReason.NONE,
    val recoveredViaSnapshot: Boolean = false,
)

/**
 * Orchestrates `POST /v2/turns` -> `GET /v2/turns/{id}/events` -> automatic `410 Gone` / gap
 * recovery via `GET /v2/turns/{id}/snapshot`, with explicit typed fallback when `/v2/turns`
 * is unavailable (404/405/501) or the device is offline.
 */
internal class LioV4TurnsSession(
    private val client: HkClient,
    private val now: () -> Instant = Instant::now,
    private val monoMs: () -> Double = { System.nanoTime() / 1_000_000.0 },
) {
    fun executeTurn(
        request: LioV4TurnCreateRequest,
        locale: G2CLocale = request.locale,
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): LioV4TurnExecutionOutcome {
        if (!client.isCurrent()) {
            return degraded(LioV4DegradationReason.SESSION_EXPIRED)
        }
        val sentAt = request.clientSentMonoMs ?: monoMs()
        val createReply = try {
            client.execute(LioV4TurnsWire.createTurnRequest(request))
        } catch (_: HkSessionLost) {
            return degraded(LioV4DegradationReason.SESSION_EXPIRED)
        } catch (_: IOException) {
            return degraded(LioV4DegradationReason.OFFLINE)
        }
        if (!client.isCurrent()) {
            return degraded(LioV4DegradationReason.SESSION_EXPIRED)
        }
        if (createReply.status != 200 && createReply.status != 201 && createReply.status != 202) {
            return degraded(classifyStatus(createReply.status))
        }

        val created = try {
            LioV4TurnsWire.decodeCreateResponse(createReply.body)
        } catch (_: IllegalArgumentException) {
            return degraded(LioV4DegradationReason.INVALID_PAYLOAD)
        }

        val reconciler = LioV4CursorReconciler(
            turnId = created.turnId,
            initialMemoryEpoch = created.memoryEpoch,
            locale = locale,
            now = now,
            authorizedTools = authorizedTools,
        )
        val metrics = LioV4TurnMetrics(sentMonoMs = sentAt)

        val eventsReply = try {
            client.execute(LioV4TurnsWire.eventsRequest(created.turnId, afterSeq = 0, acceptSse = true))
        } catch (_: HkSessionLost) {
            return degraded(LioV4DegradationReason.SESSION_EXPIRED, created.turnId)
        } catch (_: IOException) {
            return degraded(LioV4DegradationReason.OFFLINE, created.turnId)
        }
        if (!client.isCurrent()) {
            return degraded(LioV4DegradationReason.SESSION_EXPIRED, created.turnId)
        }

        var recoveredViaSnapshot = false
        var finalStatus = created.status

        if (eventsReply.status == 200) {
            val parsedEvents = try {
                LioV4TurnsWire.parseSseEvents(eventsReply.body.decodeToString(throwOnInvalidSequence = true))
            } catch (_: CharacterCodingException) {
                return degraded(LioV4DegradationReason.INVALID_PAYLOAD, created.turnId)
            } catch (_: IllegalArgumentException) {
                return degraded(LioV4DegradationReason.INVALID_PAYLOAD, created.turnId)
            }
            for (ev in parsedEvents) {
                val res = reconciler.ingest(ev)
                for (applied in res.newlyApplied) {
                    metrics.recordAppliedEvent(applied, atMonoMs = monoMs())
                    if (applied.eventType == LioV4TurnEventType.END) finalStatus = LioV4TurnStatus.COMPLETED
                    if (applied.eventType == LioV4TurnEventType.STOP) finalStatus = LioV4TurnStatus.STOPPED
                }
            }
        } else if (eventsReply.status != 410) {
            return degraded(classifyStatus(eventsReply.status), created.turnId)
        }

        if (eventsReply.status == 410 || reconciler.needsResync) {
            reconciler.prepareForReconnect()
            val snapReply = try {
                client.execute(LioV4TurnsWire.snapshotRequest(created.turnId))
            } catch (_: HkSessionLost) {
                return degraded(LioV4DegradationReason.SESSION_EXPIRED, created.turnId)
            } catch (_: IOException) {
                return degraded(LioV4DegradationReason.OFFLINE, created.turnId)
            }
            if (!client.isCurrent()) {
                return degraded(LioV4DegradationReason.SESSION_EXPIRED, created.turnId)
            }
            if (snapReply.status != 200) {
                return degraded(classifyStatus(snapReply.status), created.turnId)
            }
            val snapshot = try {
                LioV4TurnsWire.decodeSnapshot(snapReply.body)
            } catch (_: IllegalArgumentException) {
                return degraded(LioV4DegradationReason.INVALID_PAYLOAD, created.turnId)
            }
            val snapResult = reconciler.applyAuthorizedSnapshot(snapshot)
            if (snapResult.staleEpochRejected) {
                return degraded(LioV4DegradationReason.NEEDS_RESYNC, created.turnId)
            }
            recoveredViaSnapshot = true
            finalStatus = snapshot.status
            for (applied in snapResult.snapshotNewlyAppliedEvents) {
                metrics.recordAppliedEvent(applied, atMonoMs = monoMs())
            }
        }

        val (blocks1, answerV2) = reconciler.latestStructuredBlocks(now())
        val degradation = if (reconciler.needsResync) LioV4DegradationReason.NEEDS_RESYNC else LioV4DegradationReason.NONE
        return LioV4TurnExecutionOutcome(
            turnId = created.turnId,
            status = finalStatus,
            appliedEvents = reconciler.appliedEvents,
            blocks1 = blocks1,
            answerBlocksV2 = answerV2,
            metrics = metrics,
            degradation = degradation,
            recoveredViaSnapshot = recoveredViaSnapshot,
        )
    }

    private fun classifyStatus(status: Int): LioV4DegradationReason = when (status) {
        401, 403 -> LioV4DegradationReason.SESSION_EXPIRED
        404, 405, 501 -> LioV4DegradationReason.UNSUPPORTED_FALLBACK_TO_LEGACY
        429 -> LioV4DegradationReason.RATE_LIMITED
        in 500..599 -> LioV4DegradationReason.UNAVAILABLE
        else -> LioV4DegradationReason.INVALID_PAYLOAD
    }

    private fun degraded(reason: LioV4DegradationReason, turnId: String? = null): LioV4TurnExecutionOutcome =
        LioV4TurnExecutionOutcome(
            turnId = turnId,
            status = null,
            appliedEvents = emptyList(),
            blocks1 = null,
            answerBlocksV2 = null,
            metrics = null,
            degradation = reason,
        )
}
