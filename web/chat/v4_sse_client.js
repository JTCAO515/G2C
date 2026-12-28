// Go2China v4 Focus-First Architecture — SSE v2 Client, Continuous Cursor Reconciler,
// Re-Auth & Empty Tombstone Handling, 410 Gone Authorized Snapshot Fallback,
// UNKNOWN Action Reconciliation by Original action_id, and Client Monotonic Clock Telemetry.
// Aligned 1:1 with backend/cj_api/lio_v4_turns.py. Pure ES module (browser & Node.js compatible).

import { permitsText } from './public-display.js';
import {
  degradeExpiredAnswerBlocks,
  isAnswerBlockV2Candidate,
} from './v4_answer_block_v2.js';
import { epochsEqual } from './v4_focus_bar.js';
import { normalizeV4Locale, v4t } from './v4_i18n.js';

export const V4_EVENT_TYPES = Object.freeze([
  'status',
  'verified_block',
  'proposal',
  'receipt',
  'end',
  'stop',
]);

export const TERMINAL_EVENT_TYPES = new Set(['end', 'stop']);
export const USEFUL_EVENT_TYPES = new Set(['verified_block', 'proposal', 'receipt']);

const AUTHORITATIVE_RECEIPT_KEYS = Object.freeze([
  'action_id',
  'outcome',
  'journey_id',
  'journey_version',
  'basis_id',
  'committed_at',
]);

export class SseContractError extends Error {
  constructor(message) {
    super(message);
    this.name = 'SseContractError';
  }
}

export class ActionIdConflictError extends Error {
  constructor(message, { actionId = null, status = 409 } = {}) {
    super(message);
    this.name = 'ActionIdConflictError';
    this.actionId = actionId;
    this.status = status;
  }
}

function defaultMonoNow() {
  if (typeof globalThis.performance?.now === 'function') {
    return globalThis.performance.now();
  }
  return Date.now();
}

/**
 * Validate and fail-closed sanitize a single wire event from `/v2/turns/{id}/events` or `/snapshot`.
 * - Enforces `tombstone === true => payload === null`.
 * - Enforces redacted committed receipt preserves authoritative `SAVED` fields while stripping leaked prose.
 */
export function normalizeWireEvent(raw, { locale = 'en', now = null, authorizedTools = null } = {}) {
  if (!raw || typeof raw !== 'object') {
    throw new SseContractError('wire event must be an object');
  }
  const seq = raw.seq;
  if (typeof seq === 'boolean' || !Number.isSafeInteger(seq) || seq < 1) {
    throw new SseContractError(`invalid event seq: ${String(seq)}`);
  }
  const eventType = raw.event_type;
  if (!V4_EVENT_TYPES.includes(eventType)) {
    throw new SseContractError(`invalid event_type: ${String(eventType)}`);
  }
  const turnId = typeof raw.turn_id === 'string' && raw.turn_id ? raw.turn_id : '';
  const cursor = typeof raw.cursor === 'string' && raw.cursor ? raw.cursor : `seq:${seq}`;
  const tombstone = raw.tombstone === true;
  const redacted = raw.redacted === true;

  if (tombstone) {
    // Fail-closed: tombstone events MUST NEVER retain payload!
    return Object.freeze({
      turn_id: turnId,
      seq,
      event_type: eventType,
      cursor,
      tombstone: true,
      redacted: false,
      payload: null,
      display_placeholder: v4t(normalizeV4Locale(locale), 'eventTombstone'),
    });
  }

  let payload = raw.payload === undefined ? null : raw.payload;
  if (payload !== null && (typeof payload !== 'object' || Array.isArray(payload))) {
    throw new SseContractError('event payload must be an object or null');
  }

  if (eventType === 'receipt' && redacted && payload !== null) {
    // Preserve authoritative SAVED state while stripping any unredacted display fields (Case #28)
    const safe = {};
    for (const k of AUTHORITATIVE_RECEIPT_KEYS) {
      if (Object.hasOwn(payload, k)) safe[k] = payload[k];
    }
    safe.display_redacted = true;
    const version = Number.isSafeInteger(safe.journey_version) ? safe.journey_version : '';
    safe.display_summary = v4t(normalizeV4Locale(locale), 'receiptSavedRedacted', { version });
    payload = Object.freeze(safe);
  } else if (payload !== null) {
    // Deep clone + strip any forbidden hidden-reasoning keys if upstream ever sent them
    const clone = JSON.parse(JSON.stringify(payload));
    delete clone.reasoning_content;
    delete clone.chain_of_thought;
    delete clone.hidden_thought;
    // Closed AnswerBlock.v2 inbound gate (#A01 P0-03 / #A02 WS3-P0-1):
    // Validate & degrade naturally expired blocks on verified_block; fail closed to tombstone on any violation.
    if (eventType === 'verified_block' && isAnswerBlockV2Candidate(clone)) {
      try {
        const { batch } = degradeExpiredAnswerBlocks(clone, {
          now: now ?? new Date(),
          locale: normalizeV4Locale(locale),
          authorizedTools,
        });
        payload = Object.freeze(batch);
      } catch {
        return Object.freeze({
          turn_id: turnId,
          seq,
          event_type: eventType,
          cursor,
          tombstone: true,
          redacted: false,
          payload: null,
          display_placeholder: v4t(normalizeV4Locale(locale), 'eventTombstone'),
        });
      }
    } else {
      payload = Object.freeze(clone);
    }
  }

  return Object.freeze({
    turn_id: turnId,
    seq,
    event_type: eventType,
    cursor,
    tombstone: false,
    redacted,
    payload,
  });
}

// ---------------------------------------------------------------------------
// Incremental SSE Frame Parser (zero buffering across chunk boundaries)
// ---------------------------------------------------------------------------

export class SseFrameParser {
  constructor() {
    this._buffer = '';
    this._eventName = null;
    this._eventId = null;
    this._dataLines = [];
  }

  /** Feed an arbitrary UTF-8 chunk; immediately yields every completed SSE frame. */
  feed(chunk) {
    if (typeof chunk !== 'string' || !chunk.length) return [];
    this._buffer += chunk.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    const frames = [];
    let newlineIdx;
    while ((newlineIdx = this._buffer.indexOf('\n')) !== -1) {
      const line = this._buffer.slice(0, newlineIdx);
      this._buffer = this._buffer.slice(newlineIdx + 1);
      if (line === '') {
        const frame = this._flush();
        if (frame) frames.push(frame);
        continue;
      }
      if (line.startsWith(':')) continue; // SSE comment / keepalive
      const colonIdx = line.indexOf(':');
      const field = colonIdx === -1 ? line : line.slice(0, colonIdx);
      let value = colonIdx === -1 ? '' : line.slice(colonIdx + 1);
      if (value.startsWith(' ')) value = value.slice(1);
      if (field === 'event') this._eventName = value;
      else if (field === 'id') this._eventId = value;
      else if (field === 'data') this._dataLines.push(value);
    }
    return frames;
  }

  /** Flush any trailing frame when stream closes cleanly without trailing blank line. */
  finish() {
    const frames = [];
    if (this._buffer.length > 0) {
      frames.push(...this.feed('\n'));
    }
    const last = this._flush();
    if (last) frames.push(last);
    return frames;
  }

  _flush() {
    if (this._dataLines.length === 0 && this._eventName === null && this._eventId === null) {
      return null;
    }
    const frame = Object.freeze({
      event: this._eventName,
      id: this._eventId,
      data: this._dataLines.join('\n'),
    });
    this._eventName = null;
    this._eventId = null;
    this._dataLines = [];
    return frame;
  }
}

// ---------------------------------------------------------------------------
// Strict Monotonic Sequence Reconciler (exact parity with lio_v4_turns.py & Swift)
// ---------------------------------------------------------------------------

function restrictionRank(ev) {
  if (ev.tombstone === true) return 2;
  if (ev.redacted === true) return 1;
  return 0;
}

function canonicalWirePayload(value) {
  if (value === null || value === undefined || typeof value !== 'object') return value;
  if (Array.isArray(value)) return value.map(canonicalWirePayload);
  const out = {};
  for (const k of Object.keys(value).sort()) {
    out[k] = canonicalWirePayload(value[k]);
  }
  return out;
}

function eventsStructurallyEqual(a, b) {
  if (!a || !b) return false;
  if (
    a.seq !== b.seq ||
    a.event_type !== b.event_type ||
    a.tombstone !== b.tombstone ||
    a.redacted !== b.redacted ||
    (a.turn_id && b.turn_id && a.turn_id !== b.turn_id)
  ) {
    return false;
  }
  return JSON.stringify(canonicalWirePayload(a.payload)) === JSON.stringify(canonicalWirePayload(b.payload));
}

function validateMemoryEpochValue(epoch, label = 'memory_epoch') {
  if (epoch === undefined || epoch === null) {
    return epoch;
  }
  if (typeof epoch === 'boolean' || !Number.isSafeInteger(epoch) || epoch < 0) {
    throw new SseContractError(`${label} must be null/undefined or a non-negative integer (got ${String(epoch)})`);
  }
  return epoch;
}

function isEpochRegression(currentEpoch, incomingEpoch) {
  validateMemoryEpochValue(currentEpoch, 'current memory_epoch');
  validateMemoryEpochValue(incomingEpoch, 'snapshot memory_epoch');
  if (currentEpoch === undefined || currentEpoch === null) {
    return false;
  }
  if (incomingEpoch === undefined || incomingEpoch === null) {
    // An initialized epoch (>= 0) can NEVER regress back to unobserved null/undefined.
    return true;
  }
  return incomingEpoch < currentEpoch;
}

export class CursorStreamReconciler {
  constructor({ locale = 'en', initialMemoryEpoch = undefined, turnId = null, now = null, authorizedTools = null } = {}) {
    this._locale = normalizeV4Locale(locale);
    this._turnId = typeof turnId === 'string' && turnId ? turnId : null;
    this._now = typeof now === 'function' ? now : (now !== null && now !== undefined ? () => now : null);
    this._authorizedTools = authorizedTools;
    validateMemoryEpochValue(initialMemoryEpoch, 'initialMemoryEpoch');
    this.lastAppliedSeq = 0;
    this.appliedEvents = []; // ordered array of unique applied events
    this._appliedBySeq = new Map(); // seq -> index in appliedEvents
    this._buffered = new Map(); // seq -> out-of-order event awaiting gap fill
    this._tombstonedSeqs = new Set(); // permanently tombstoned seqs (never resurrected!)
    this._redactedSeqs = new Set(); // permanently redacted seqs (can only upgrade to tombstone)
    this.duplicateCount = 0;
    this.outOfOrderCount = 0;
    this.staleEpochRejectedCount = 0;
    this.sequenceConflictCount = 0;
    this.needsResync = false;
    this.missingGapSeqs = [];
    this.terminalReached = false;
    this.terminalEventType = null;
    this.lastKnownMemoryEpoch = initialMemoryEpoch; // undefined = unobserved yet; null = unobserved row on server
    this._committedActionIds = new Set(); // guarantees zero duplicate commit / billing
  }

  get resumeAfterSeq() {
    return this.lastAppliedSeq;
  }

  get resumeLastEventId() {
    return `seq:${this.lastAppliedSeq}`;
  }

  get pendingSeqs() {
    return [...this._buffered.keys()].sort((a, b) => a - b);
  }

  /** Purge any buffered out-of-order events before reconnect/snapshot so stale pre-withdrawal data cannot survive. */
  clearBuffer() {
    this._buffered.clear();
  }

  _recordRestriction(ev) {
    if (ev.tombstone) {
      this._tombstonedSeqs.add(ev.seq);
      this._redactedSeqs.delete(ev.seq);
    } else if (ev.redacted) {
      this._redactedSeqs.add(ev.seq);
    }
  }

  _existingRankFor(seq, ev) {
    let rank = ev ? restrictionRank(ev) : 0;
    if (this._tombstonedSeqs.has(seq)) rank = Math.max(rank, 2);
    else if (this._redactedSeqs.has(seq)) rank = Math.max(rank, 1);
    return rank;
  }

  /**
   * Ingest one wire event.
   * - Enforces strict one-way privacy restriction lattice (`normal < redacted < tombstone`):
   *   fence upgrades overwrite in-place; downgrades/resurrections are strictly rejected!
   * - Same-seq conflicting content fails closed (increments `sequenceConflictCount`, sets `needsResync = true`,
   *   never overwrites and never re-triggers receipt/write side effects).
   * - Contiguous draining (`1,2,2,4` -> applies `1,2`, holds `4`, resumes `after_seq=2` -> `3,4`).
   */
  ingest(rawEvent) {
    const event = normalizeWireEvent(rawEvent, {
      locale: this._locale,
      now: this._now ? this._now() : null,
      authorizedTools: this._authorizedTools,
    });
    if (this._turnId && event.turn_id && event.turn_id !== this._turnId) {
      this.sequenceConflictCount += 1;
      this.needsResync = true;
      return [];
    }
    const inRank = restrictionRank(event);

    // Already-applied seq: enforce strict one-way restriction lattice + fail-closed conflict detection
    if (this._appliedBySeq.has(event.seq)) {
      const idx = this._appliedBySeq.get(event.seq);
      const prev = this.appliedEvents[idx];
      const prevRank = this._existingRankFor(event.seq, prev);
      if (inRank > prevRank) {
        this.appliedEvents[idx] = event;
        this._recordRestriction(event);
        if (TERMINAL_EVENT_TYPES.has(event.event_type)) {
          this.terminalReached = true;
          this.terminalEventType = event.event_type;
        }
        return [event];
      }
      if (inRank < prevRank) {
        // NEVER resurrect a tombstone or un-redact a receipt!
        this.sequenceConflictCount += 1;
        this.needsResync = true;
        return [];
      }
      if (eventsStructurallyEqual(prev, event)) {
        this.duplicateCount += 1;
        return [];
      }
      // Same seq + same restriction level + different content -> fail-closed conflict (never last-writer-wins!)
      this.sequenceConflictCount += 1;
      this.needsResync = true;
      return [];
    }

    // Already-buffered out-of-order seq: enforce same one-way lattice & conflict detection
    if (this._buffered.has(event.seq)) {
      const prevBuf = this._buffered.get(event.seq);
      const prevRank = this._existingRankFor(event.seq, prevBuf);
      if (inRank > prevRank) {
        this._buffered.set(event.seq, event);
        this._recordRestriction(event);
        return [];
      }
      if (inRank < prevRank) {
        this.sequenceConflictCount += 1;
        this.needsResync = true;
        return [];
      }
      if (eventsStructurallyEqual(prevBuf, event)) {
        this.duplicateCount += 1;
        return [];
      }
      this.sequenceConflictCount += 1;
      this.needsResync = true;
      return [];
    }

    // Never allow resurrection of a previously tombstoned/redacted seq
    if (this._tombstonedSeqs.has(event.seq) && inRank < 2) {
      this.sequenceConflictCount += 1;
      this.needsResync = true;
      return [];
    }
    if (this._redactedSeqs.has(event.seq) && inRank < 1) {
      this.sequenceConflictCount += 1;
      this.needsResync = true;
      return [];
    }

    // Single terminal constraint: ignore new trailing events after terminal end/stop
    if (this.terminalReached) {
      this.duplicateCount += 1;
      return [];
    }

    if (event.seq <= this.lastAppliedSeq) {
      this.duplicateCount += 1;
      return [];
    }

    if (event.seq > this.lastAppliedSeq + 1) {
      this.outOfOrderCount += 1;
      this._buffered.set(event.seq, event);
      this._recordRestriction(event);
      return [];
    }

    const newlyApplied = [];
    this._buffered.set(event.seq, event);
    while (this._buffered.has(this.lastAppliedSeq + 1)) {
      const nextSeq = this.lastAppliedSeq + 1;
      const nxt = this._buffered.get(nextSeq);
      this._buffered.delete(nextSeq);
      this.lastAppliedSeq = nxt.seq;
      this._appliedBySeq.set(nxt.seq, this.appliedEvents.length);
      this.appliedEvents.push(nxt);
      this._recordRestriction(nxt);
      newlyApplied.push(nxt);
      if (nxt.event_type === 'receipt' && nxt.payload?.action_id) {
        this._committedActionIds.add(nxt.payload.action_id);
      }
      if (TERMINAL_EVENT_TYPES.has(nxt.event_type)) {
        this.terminalReached = true;
        this.terminalEventType = nxt.event_type;
        this._buffered.clear();
        break;
      }
    }
    return newlyApplied;
  }

  /**
   * Reconcile a freshly fence-authorized snapshot returned after `410 Gone` (or privacy withdrawal):
   * - P02 / R03: Strictly monotonic `memory_epoch` gate — rejects late snapshots with a lower or
   *   regressed `memory_epoch` without mutating epoch or resurrecting tombstones!
   * - R03: Strict one-way restriction lattice (`normal < redacted < tombstone`) — even same-epoch
   *   snapshots can NEVER overwrite a tombstone back to plaintext or un-redact a receipt!
   * - P06 / R04: Contiguous-prefix verification — internal/leading/tail gaps like `[1, 3]` advance
   *   `lastAppliedSeq` ONLY through the contiguous prefix (`1`) and set `hasInternalGap: true`,
   *   `missingSeqs: [2]`, `needsResync: true` (NEVER skips to `3` or `snapshot.last_seq`!).
   * - R04: Same-seq conflicting content fails closed without overwriting or duplicating side effects.
   * - Unconditionally clears `_buffered` on accepted snapshots.
   */
  applySnapshot(snapshot, { authorizedMinRetainedSeq = null } = {}) {
    if (!snapshot || !Array.isArray(snapshot.events)) {
      throw new SseContractError('invalid TurnSnapshotResponse');
    }
    const snapTurnId = typeof snapshot.turn_id === 'string' && snapshot.turn_id ? snapshot.turn_id : null;
    if (this._turnId && snapTurnId && snapTurnId !== this._turnId) {
      this.sequenceConflictCount += 1;
      this.needsResync = true;
      return Object.freeze({
        newlyApplied: Object.freeze([]),
        updatedInPlace: Object.freeze([]),
        lastAppliedSeq: this.lastAppliedSeq,
        terminalReached: this.terminalReached,
        staleEpochRejected: false,
        hasInternalGap: false,
        missingSeqs: Object.freeze([]),
        hasSequenceConflict: true,
        needsResync: true,
      });
    }

    const snapEpoch = Object.hasOwn(snapshot, 'memory_epoch') ? snapshot.memory_epoch : undefined;
    // 1. Strict monotonic epoch gate (P02 / R03): drop regressed/stale-epoch snapshots completely!
    if (isEpochRegression(this.lastKnownMemoryEpoch, snapEpoch)) {
      this.staleEpochRejectedCount += 1;
      return Object.freeze({
        newlyApplied: Object.freeze([]),
        updatedInPlace: Object.freeze([]),
        lastAppliedSeq: this.lastAppliedSeq,
        terminalReached: this.terminalReached,
        staleEpochRejected: true,
        hasInternalGap: false,
        missingSeqs: Object.freeze([]),
        hasSequenceConflict: false,
        needsResync: false,
      });
    }

    // Unconditionally clear out-of-order buffer on accepted snapshot recovery
    this._buffered.clear();

    const normalized = snapshot.events.map((raw) =>
      normalizeWireEvent(raw, {
        locale: this._locale,
        now: this._now ? this._now() : null,
        authorizedTools: this._authorizedTools,
      }),
    );
    for (const ev of normalized) {
      if (snapTurnId && ev.turn_id && ev.turn_id !== snapTurnId) {
        this.sequenceConflictCount += 1;
        this.needsResync = true;
        return Object.freeze({
          newlyApplied: Object.freeze([]),
          updatedInPlace: Object.freeze([]),
          lastAppliedSeq: this.lastAppliedSeq,
          terminalReached: this.terminalReached,
          staleEpochRejected: false,
          hasInternalGap: false,
          missingSeqs: Object.freeze([]),
          hasSequenceConflict: true,
          needsResync: true,
        });
      }
    }

    const rawSorted = normalized.sort((a, b) => a.seq - b.seq);
    const dedupedSorted = [];
    for (const ev of rawSorted) {
      const prev = dedupedSorted.at(-1);
      if (prev && prev.seq === ev.seq) {
        if (eventsStructurallyEqual(prev, ev)) continue;
        // Conflicting duplicate seq inside the same snapshot -> fail closed!
        this.sequenceConflictCount += 1;
        this.needsResync = true;
        return Object.freeze({
          newlyApplied: Object.freeze([]),
          updatedInPlace: Object.freeze([]),
          lastAppliedSeq: this.lastAppliedSeq,
          terminalReached: this.terminalReached,
          staleEpochRejected: false,
          hasInternalGap: false,
          missingSeqs: Object.freeze([]),
          hasSequenceConflict: true,
          needsResync: true,
        });
      }
      dedupedSorted.push(ev);
    }

    const newlyApplied = [];
    const updatedInPlace = [];

    const explicitMinRetained =
      Number.isSafeInteger(snapshot.min_retained_seq) && snapshot.min_retained_seq >= 1
        ? snapshot.min_retained_seq
        : null;
    const authMinRetained =
      Number.isSafeInteger(authorizedMinRetainedSeq) && authorizedMinRetainedSeq >= 1
        ? authorizedMinRetainedSeq
        : null;
    // P0-1 / R04: Default windowStart MUST be anchored at 1 unless the server explicitly declares
    // an authorized truncation floor (`snapshot.min_retained_seq` or 410 `authorizedMinRetainedSeq`).
    const windowStart =
      explicitMinRetained !== null
        ? explicitMinRetained
        : authMinRetained !== null
          ? authMinRetained
          : 1;

    const epochChangedOrUnknown =
      this.lastKnownMemoryEpoch == null ||
      snapEpoch == null ||
      !epochsEqual(snapEpoch, this.lastKnownMemoryEpoch);

    // 2. Pre-window fail-closed purge on retention eviction with unknown or advanced epoch
    if (windowStart > 1 && epochChangedOrUnknown) {
      for (let i = 0; i < this.appliedEvents.length; i++) {
        const prev = this.appliedEvents[i];
        if (prev.seq >= windowStart) continue;
        if (prev.event_type === 'receipt') {
          if (!prev.tombstone && !prev.redacted) {
            const redacted = normalizeWireEvent(
              { ...prev, tombstone: false, redacted: true },
              { locale: this._locale },
            );
            this.appliedEvents[i] = redacted;
            this._recordRestriction(redacted);
            updatedInPlace.push(redacted);
          }
        } else if (!prev.tombstone && prev.event_type !== 'status') {
          const tomb = normalizeWireEvent(
            { ...prev, tombstone: true, redacted: false, payload: null },
            { locale: this._locale },
          );
          this.appliedEvents[i] = tomb;
          this._recordRestriction(tomb);
          updatedInPlace.push(tomb);
        }
      }
    }

    // 3. Contiguous-prefix gap check (P06 / R04): NEVER advance past unaccounted internal/leading/tail gaps!
    const contiguousEvents = [];
    const missingSeqs = [];
    let hasInternalGap = false;
    const declaredLastSeq = Number.isSafeInteger(snapshot.last_seq) ? snapshot.last_seq : 0;

    if (dedupedSorted.length === 0) {
      if (declaredLastSeq > this.lastAppliedSeq) {
        hasInternalGap = true;
        const startGap = Math.max(windowStart, this.lastAppliedSeq + 1);
        for (let s = startGap; s <= declaredLastSeq; s++) missingSeqs.push(s);
      }
    } else {
      let expectedSeq = windowStart;
      if (dedupedSorted[0].seq > expectedSeq) {
        hasInternalGap = true;
        const unappliedMissing = [];
        for (let s = expectedSeq; s < dedupedSorted[0].seq; s++) {
          if (!this._appliedBySeq.has(s)) unappliedMissing.push(s);
        }
        if (unappliedMissing.length > 0) {
          missingSeqs.push(...unappliedMissing);
        } else {
          for (let s = expectedSeq; s < dedupedSorted[0].seq; s++) missingSeqs.push(s);
        }
      } else {
        for (const ev of dedupedSorted) {
          if (ev.seq === expectedSeq) {
            contiguousEvents.push(ev);
            expectedSeq += 1;
          } else if (ev.seq > expectedSeq) {
            hasInternalGap = true;
            for (let s = expectedSeq; s < ev.seq; s++) missingSeqs.push(s);
            break;
          }
        }
        if (!hasInternalGap && declaredLastSeq >= expectedSeq) {
          hasInternalGap = true;
          for (let s = expectedSeq; s <= declaredLastSeq; s++) missingSeqs.push(s);
        }
      }
    }

    // 4. Apply ONLY contiguousEvents under strict one-way restriction lattice + conflict fail-closed!
    let hasSequenceConflict = false;
    let maxSafeAppliedSeq = this.lastAppliedSeq;

    for (const ev of contiguousEvents) {
      const inRank = restrictionRank(ev);
      if (this._appliedBySeq.has(ev.seq)) {
        const idx = this._appliedBySeq.get(ev.seq);
        const prev = this.appliedEvents[idx];
        const prevRank = this._existingRankFor(ev.seq, prev);
        if (inRank > prevRank) {
          this.appliedEvents[idx] = ev;
          this._recordRestriction(ev);
          updatedInPlace.push(ev);
          if (TERMINAL_EVENT_TYPES.has(ev.event_type)) {
            this.terminalReached = true;
            this.terminalEventType = ev.event_type;
          }
        } else if (inRank < prevRank) {
          // NEVER allow a snapshot (even same-epoch!) to resurrect a tombstone or un-redact a receipt!
          hasSequenceConflict = true;
          this.sequenceConflictCount += 1;
          break;
        } else if (!eventsStructurallyEqual(prev, ev)) {
          // Same seq + same restriction level + conflicting content -> fail closed!
          hasSequenceConflict = true;
          this.sequenceConflictCount += 1;
          break;
        }
        maxSafeAppliedSeq = Math.max(maxSafeAppliedSeq, ev.seq);
        continue;
      }

      if (this.terminalReached) break;
      if (this._tombstonedSeqs.has(ev.seq) && inRank < 2) {
        hasSequenceConflict = true;
        this.sequenceConflictCount += 1;
        break;
      }
      if (this._redactedSeqs.has(ev.seq) && inRank < 1) {
        hasSequenceConflict = true;
        this.sequenceConflictCount += 1;
        break;
      }

      this._appliedBySeq.set(ev.seq, this.appliedEvents.length);
      this.appliedEvents.push(ev);
      this._recordRestriction(ev);
      newlyApplied.push(ev);
      maxSafeAppliedSeq = Math.max(maxSafeAppliedSeq, ev.seq);
      if (ev.event_type === 'receipt' && ev.payload?.action_id) {
        this._committedActionIds.add(ev.payload.action_id);
      }
      if (TERMINAL_EVENT_TYPES.has(ev.event_type)) {
        this.terminalReached = true;
        this.terminalEventType = ev.event_type;
      }
    }

    // Rebuild sorted appliedEvents & index map
    this.appliedEvents.sort((a, b) => a.seq - b.seq);
    this._appliedBySeq.clear();
    for (let i = 0; i < this.appliedEvents.length; i++) {
      this._appliedBySeq.set(this.appliedEvents[i].seq, i);
    }

    // P06: Advance cursor ONLY across the verified contiguous prefix (NEVER jump over gap #2 to snapshot.last_seq!)
    this.lastAppliedSeq = Math.max(this.lastAppliedSeq, maxSafeAppliedSeq);

    // Strictly monotonic memory_epoch advance
    if (snapEpoch !== undefined && snapEpoch !== null) {
      this.lastKnownMemoryEpoch =
        typeof this.lastKnownMemoryEpoch === 'number'
          ? Math.max(this.lastKnownMemoryEpoch, snapEpoch)
          : snapEpoch;
    } else if (snapEpoch === null && this.lastKnownMemoryEpoch === undefined) {
      this.lastKnownMemoryEpoch = null;
    }

    const resyncRequired = hasInternalGap || hasSequenceConflict;
    this.needsResync = resyncRequired;
    this.missingGapSeqs = [...missingSeqs];

    if (
      !resyncRequired &&
      (snapshot.status === 'completed' || snapshot.status === 'stopped') &&
      this.lastAppliedSeq >= declaredLastSeq
    ) {
      this.terminalReached = true;
      if (!this.terminalEventType) {
        this.terminalEventType = snapshot.status === 'completed' ? 'end' : 'stop';
      }
    }

    return Object.freeze({
      newlyApplied: Object.freeze(newlyApplied),
      updatedInPlace: Object.freeze(updatedInPlace),
      lastAppliedSeq: this.lastAppliedSeq,
      terminalReached: this.terminalReached,
      staleEpochRejected: false,
      hasInternalGap,
      missingSeqs: Object.freeze(missingSeqs),
      hasSequenceConflict,
      needsResync: resyncRequired,
    });
  }

  hasCommittedAction(actionId) {
    return this._committedActionIds.has(actionId);
  }
}

// ---------------------------------------------------------------------------
// Client Monotonic Clock Telemetry (`performance.now()`) — Spec §5 & Case #24/#25
// ---------------------------------------------------------------------------

const NON_USEFUL_KINDS = new Set([
  'status',
  'skeleton',
  'clarify',
  'clarification',
  'help',
  'emergency',
  'thinking',
  'metadata',
  'meta',
  'placeholder',
  'loading',
  'tool_action_strip',
  'buttons',
]);

const PROSE_KEYS = Object.freeze([
  'text',
  'content',
  'body_markdown',
  'markdown',
  'body',
  'summary',
  'answer',
  'message',
]);

const DISPLAY_KEYS = Object.freeze([
  ...PROSE_KEYS,
  'title',
  'headline',
  'name',
  'name_zh',
  'name_en',
  'venue_name',
  'place_name',
  'city_name',
  'label',
  'description',
  'subtitle',
]);

function isReadableString(val) {
  return typeof val === 'string' && val.trim().length > 0 && permitsText(val);
}

function isDisqualifiedPayload(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return true;
  if (payload.skeleton === true) return true;
  if (payload.verified === false) return true;
  if (payload.provenance_complete === false) return true;
  if (payload.plan_verified === false) return true;
  if (payload.partial_plan === true) return true;
  if (payload.batch_complete === false) return true;
  if (payload.hidden === true) return true;
  if (payload.visible === false) return true;
  if (payload.surface_visible === false) return true;
  if (payload.background === true) return true;
  if (payload.expired === true) return true;
  if (payload.asset_invalid === true) return true;
  if (payload.action === 'reselect_required') return true;
  for (const kindKey of ['kind', 'ui_kind', 'block_kind', 'type']) {
    const raw = payload[kindKey];
    if (typeof raw === 'string' && NON_USEFUL_KINDS.has(raw.toLowerCase())) return true;
  }
  return false;
}

function hasReadableDisplayField(obj) {
  if (isDisqualifiedPayload(obj)) return false;
  if (
    typeof obj.type === 'string' &&
    ['tool_action_strip', 'skeleton', 'clarify', 'help', 'metadata', 'meta', 'buttons'].includes(
      obj.type.toLowerCase(),
    )
  ) {
    return false;
  }
  for (const k of DISPLAY_KEYS) {
    if (isReadableString(obj[k])) return true;
  }
  if (Array.isArray(obj.runs)) {
    for (const run of obj.runs) {
      if (run && typeof run === 'object' && isReadableString(run.text)) return true;
    }
  }
  for (const nestedKey of ['stops', 'items', 'days']) {
    if (Array.isArray(obj[nestedKey]) && hasReadableArrayElement(obj[nestedKey])) return true;
  }
  return false;
}

function hasReadableArrayElement(arr) {
  for (const el of arr) {
    if (isReadableString(el)) return true;
    if (el && typeof el === 'object' && !Array.isArray(el) && hasReadableDisplayField(el)) return true;
  }
  return false;
}

function payloadHasReadableProse(payload) {
  if (isDisqualifiedPayload(payload)) return false;
  for (const k of PROSE_KEYS) {
    if (isReadableString(payload[k])) return true;
  }
  if (Array.isArray(payload.blocks)) {
    for (const blk of payload.blocks) {
      if (!blk || typeof blk !== 'object' || isDisqualifiedPayload(blk)) continue;
      const t = typeof blk.type === 'string' ? blk.type.toLowerCase() : '';
      if (t === 'prose' || t === 'text') {
        if (isReadableString(blk.text) || isReadableString(blk.body)) return true;
        if (Array.isArray(blk.runs)) {
          for (const run of blk.runs) {
            if (run && typeof run === 'object' && isReadableString(run.text)) return true;
          }
        }
      }
    }
  }
  return false;
}

function payloadHasReadableStructuredContent(eventType, payload) {
  if (isDisqualifiedPayload(payload)) return false;
  for (const key of ['blocks', 'cards', 'places', 'stops', 'days', 'items', 'compare_panels', 'sections']) {
    if (Array.isArray(payload[key]) && hasReadableArrayElement(payload[key])) return true;
  }
  for (const key of ['proposal', 'draft', 'share_card', 'offline_card', 'card']) {
    if (payload[key] && typeof payload[key] === 'object' && !Array.isArray(payload[key])) {
      if (hasReadableDisplayField(payload[key])) return true;
    }
  }
  if (eventType === 'proposal') {
    for (const key of ['venue_name', 'venueName', 'title', 'headline', 'localDateLabel']) {
      if (isReadableString(payload[key])) return true;
    }
  }
  return false;
}

export class TurnMetricsTracker {
  constructor({ monoNow = defaultMonoNow } = {}) {
    this._monoNow = monoNow;
    this.sentMonoMs = null;
    this.tUsefulMs = null;
    this.tTextMs = null;
    this.tCompleteMs = null;
    this.tSaveMs = null;
    this.firstStatusMs = null;
    this.statusCount = 0;
    this.skeletonCount = 0;
    this.clarifyCount = 0;
    this.helpCount = 0;
    this.tombstoneCount = 0;
    this.verifiedBlockCount = 0;
  }

  markSent(atMonoMs = this._monoNow()) {
    this.sentMonoMs = atMonoMs;
    return atMonoMs;
  }

  /**
   * Record a rendered non-useful UI milestone (skeleton / clarify / help).
   * IRON RULE (Spec §5): NEVER sets `tUsefulMs` or `tTextMs`!
   */
  recordNonUsefulMilestone(kind) {
    if (kind === 'skeleton') this.skeletonCount += 1;
    else if (kind === 'clarify') this.clarifyCount += 1;
    else if (kind === 'help') this.helpCount += 1;
    else if (kind === 'status') {
      this.statusCount += 1;
      if (this.firstStatusMs === null && this.sentMonoMs !== null) {
        this.firstStatusMs = Math.max(0, this._monoNow() - this.sentMonoMs);
      }
    }
  }

  /**
   * Record a rendered wire event on the client monotonic clock (`performance.now()`).
   * IRON RULE (P08 / R05):
   * - `status`, tombstones, skeletons, clarify prompts, help cards, metadata-only payloads
   *   (e.g. `{block_id: 'meta'}`), buttons-only payloads, hidden tabs (`isVisible: false`),
   *   incomplete batches (`batchComplete: false`), unverified/partial plans, and
   *   `provenance_complete === false` events NEVER count toward `tUsefulMs`, `tTextMs`,
   *   or `verifiedBlockCount`!
   */
  recordRenderedEvent(
    event,
    { renderMonoMs = this._monoNow(), kindOverride = null, isVisible = true, batchComplete = true } = {},
  ) {
    if (this.sentMonoMs === null) this.sentMonoMs = renderMonoMs;
    const elapsed = Math.max(0, renderMonoMs - this.sentMonoMs);

    if (event.tombstone) {
      this.tombstoneCount += 1;
      return this.snapshot();
    }

    if (event.event_type === 'status') {
      this.statusCount += 1;
      if (this.firstStatusMs === null) this.firstStatusMs = elapsed;
      return this.snapshot();
    }

    const rawPayloadKind =
      kindOverride ||
      event.payload?.kind ||
      event.payload?.ui_kind ||
      event.payload?.block_kind ||
      event.payload?.type ||
      null;
    const payloadKind = typeof rawPayloadKind === 'string' ? rawPayloadKind.toLowerCase() : null;
    if (payloadKind === 'skeleton' || event.payload?.skeleton === true) {
      this.skeletonCount += 1;
      return this.snapshot();
    }
    if (payloadKind === 'clarify' || payloadKind === 'clarification' || event.payload?.action === 'reselect_required') {
      this.clarifyCount += 1;
      return this.snapshot();
    }
    if (payloadKind === 'help' || payloadKind === 'emergency') {
      this.helpCount += 1;
      return this.snapshot();
    }

    if (USEFUL_EVENT_TYPES.has(event.event_type)) {
      if (!isVisible || !batchComplete) {
        return this.snapshot();
      }
      const payload = event.payload;
      if (!payload || typeof payload !== 'object' || Object.keys(payload).length === 0) {
        return this.snapshot();
      }

      if (event.event_type === 'receipt') {
        if (payload.outcome === 'SAVED') {
          if (this.tUsefulMs === null) this.tUsefulMs = elapsed;
          if (this.tSaveMs === null) this.tSaveMs = elapsed;
        }
        return this.snapshot();
      }

      // Reject explicitly present null/blank `text` or `content`
      if (Object.hasOwn(payload, 'text') && !isReadableString(payload.text)) {
        return this.snapshot();
      }
      if (Object.hasOwn(payload, 'content') && !isReadableString(payload.content)) {
        return this.snapshot();
      }

      const hasProse = payloadHasReadableProse(payload);
      const hasStructured = hasProse || payloadHasReadableStructuredContent(event.event_type, payload);
      if (hasStructured) {
        if (event.event_type === 'verified_block') {
          this.verifiedBlockCount += 1;
        }
        if (this.tUsefulMs === null) {
          this.tUsefulMs = elapsed;
        }
        if (this.tTextMs === null && hasProse) {
          this.tTextMs = elapsed;
        }
      }
      return this.snapshot();
    }

    if (TERMINAL_EVENT_TYPES.has(event.event_type)) {
      if (this.tCompleteMs === null) this.tCompleteMs = elapsed;
      return this.snapshot();
    }

    return this.snapshot();
  }

  snapshot() {
    return Object.freeze({
      sentMonoMs: this.sentMonoMs,
      tUsefulMs: this.tUsefulMs,
      tTextMs: this.tTextMs,
      tCompleteMs: this.tCompleteMs,
      tSaveMs: this.tSaveMs,
      firstStatusMs: this.firstStatusMs,
      hasUsefulOutput: this.tUsefulMs !== null,
      statusCount: this.statusCount,
      skeletonCount: this.skeletonCount,
      clarifyCount: this.clarifyCount,
      helpCount: this.helpCount,
      tombstoneCount: this.tombstoneCount,
      verifiedBlockCount: this.verifiedBlockCount,
    });
  }
}

// ---------------------------------------------------------------------------
// UNKNOWN Action Reconciler strictly by Original action_id (Case #14)
// ---------------------------------------------------------------------------

export class ActionReconciler {
  constructor({ storage = null, storageKey = 'g2c.v4.pending_actions' } = {}) {
    this._storage = storage;
    this._storageKey = storageKey;
    this._actions = new Map(); // actionId -> { actionId, requestId, payloadDigest, status, result }
    this._load();
  }

  _load() {
    try {
      const raw = this._storage?.getItem?.(this._storageKey);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        for (const item of parsed) {
          if (item && typeof item.actionId === 'string') {
            this._actions.set(item.actionId, item);
          }
        }
      }
    } catch {
      /* optional storage */
    }
  }

  _persist() {
    try {
      if (!this._storage?.setItem) return;
      this._storage.setItem(this._storageKey, JSON.stringify([...this._actions.values()]));
    } catch {
      /* optional storage */
    }
  }

  get(actionId) {
    const rec = this._actions.get(actionId);
    return rec ? Object.freeze({ ...rec }) : null;
  }

  listUnknown() {
    return Object.freeze(
      [...this._actions.values()]
        .filter((a) => a.status === 'UNKNOWN')
        .map((a) => Object.freeze({ ...a })),
    );
  }

  /**
   * Submit a mutating action with deterministic `actionId` / `requestId`.
   * - Same `actionId` + different `payloadDigest` -> throws `ActionIdConflictError` (409).
   * - Network drop / timeout -> transitions strictly to `'UNKNOWN'` (NEVER `'FAILED'`, NEVER mints new ID!).
   */
  async submit({ actionId, requestId = actionId, payloadDigest, sendFn }) {
    if (typeof actionId !== 'string' || !actionId) {
      throw new SseContractError('actionId is required');
    }
    const existing = this._actions.get(actionId);
    if (existing) {
      if (existing.status === 'CONFLICT') {
        throw new ActionIdConflictError(`action_id ${actionId} is locked in CONFLICT state and cannot be retried`, {
          actionId,
          status: 409,
        });
      }
      if (existing.payloadDigest !== payloadDigest) {
        throw new ActionIdConflictError(`action_id ${actionId} already bound to different payload`, {
          actionId,
          status: 409,
        });
      }
      if (existing.status === 'SAVED' || existing.status === 'NOT_SAVED') {
        return Object.freeze({ ...existing, idempotentReplay: true });
      }
    }

    const record = {
      actionId,
      requestId,
      payloadDigest,
      status: 'UNKNOWN',
      result: null,
      attempts: (existing?.attempts || 0) + 1,
    };
    this._actions.set(actionId, record);
    this._persist();

    try {
      const resp = await sendFn({ actionId, requestId });
      if (resp?.status === 409 || resp?.error?.code === 'REQUEST_ID_CONFLICT') {
        record.status = 'CONFLICT';
        record.result = resp;
        this._persist();
        throw new ActionIdConflictError('Server rejected conflicting reuse of action_id / request_id', {
          actionId,
          status: 409,
        });
      }
      const outcome = resp?.outcome || resp?.state;
      if (outcome === 'SAVED' || outcome === 'saved') {
        record.status = 'SAVED';
        record.result = resp;
      } else if (outcome === 'NOT_SAVED' || outcome === 'not_saved') {
        record.status = 'NOT_SAVED';
        record.result = resp;
      } else {
        // Ambiguous response stays UNKNOWN — never falsely report FAILED!
        record.status = 'UNKNOWN';
        record.result = resp || null;
      }
      this._persist();
      return Object.freeze({ ...record, idempotentReplay: false });
    } catch (err) {
      if (err instanceof ActionIdConflictError) throw err;
      if (err?.status === 409) {
        record.status = 'CONFLICT';
        this._persist();
        throw new ActionIdConflictError('Server returned 409 Conflict for action_id', { actionId, status: 409 });
      }
      // Dropped connection / timeout -> preserve exact original actionId in UNKNOWN state!
      record.status = 'UNKNOWN';
      this._persist();
      return Object.freeze({ ...record, idempotentReplay: false });
    }
  }

  /**
   * Reconcile an UNKNOWN action STRICTLY by querying its original `actionId` (never mints a new ID).
   */
  async reconcile(actionId, lookupFn) {
    const record = this._actions.get(actionId);
    if (!record) return null;
    if (record.status === 'SAVED' || record.status === 'NOT_SAVED' || record.status === 'CONFLICT') {
      return Object.freeze({ ...record });
    }
    try {
      const resp = await lookupFn({ actionId: record.actionId, requestId: record.requestId });
      if (resp?.status === 409 || resp?.error?.code === 'REQUEST_ID_CONFLICT') {
        record.status = 'CONFLICT';
        record.result = resp;
        this._persist();
        throw new ActionIdConflictError('Conflict while reconciling original action_id', { actionId, status: 409 });
      }
      const outcome = resp?.outcome || resp?.state;
      if (outcome === 'SAVED' || outcome === 'saved') {
        record.status = 'SAVED';
        record.result = resp;
      } else if (outcome === 'NOT_SAVED' || outcome === 'not_saved') {
        record.status = 'NOT_SAVED';
        record.result = resp;
      } else {
        record.status = 'UNKNOWN';
      }
      this._persist();
      return Object.freeze({ ...record });
    } catch (err) {
      if (err instanceof ActionIdConflictError) throw err;
      // Still unknown — never downgrade to FAILED
      return Object.freeze({ ...record });
    }
  }

  clear() {
    this._actions.clear();
    try {
      if (typeof this._storage?.removeItem === 'function') {
        this._storage.removeItem(this._storageKey);
        return;
      }
    } catch {
      /* optional storage */
    }
    this._persist();
  }
}

// ---------------------------------------------------------------------------
// SSE v2 Streaming & Reconnection Client (`/v2/turns/{id}/events` + `/snapshot`)
// ---------------------------------------------------------------------------

function validateSameOriginRelativeUrl(rawUrl) {
  if (
    typeof rawUrl !== 'string' ||
    !rawUrl.startsWith('/') ||
    rawUrl.startsWith('//') ||
    /[\u0000-\u0020\\]/.test(rawUrl) ||
    /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(rawUrl)
  ) {
    throw new SseContractError(`snapshot_url must be a same-origin relative path (got ${String(rawUrl)})`);
  }
  return rawUrl;
}

export class V4SseClient {
  constructor({
    fetchImpl = (...args) => globalThis.fetch(...args),
    monoNow = defaultMonoNow,
    sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
    locale = () => 'en',
  } = {}) {
    this._fetch = fetchImpl;
    this._monoNow = monoNow;
    this._sleep = sleep;
    this._locale = typeof locale === 'function' ? locale : () => locale;
  }

  /**
   * Consume `/v2/turns/{turnId}/events` (SSE stream or JSON replay) with:
   * - Continuous monotonic cursor reconnect (`after_seq` + `Last-Event-ID: seq:<N>`)
   * - Clearing stale out-of-order buffer before every reconnect
   * - Strict re-authentication hook on `401` or `409 stale_session` ONLY (other 409s throw immediately)
   * - Empty tombstone rendering & cached text purging
   * - Redacted committed receipt handling (`SAVED` preserved, withdrawn fields redacted)
   * - Automatic `410 Gone` authorized snapshot recovery (`/v2/turns/{turnId}/snapshot`) with same-origin guard
   * - `performance.now()` monotonic `T_useful` / `T_text` / `T_complete` / `T_save` tracking
   */
  async consumeTurn({
    turnId,
    buildEventsUrl,
    buildSnapshotUrl,
    getHeaders = () => ({}),
    initialMemoryEpoch = undefined,
    reconciler = new CursorStreamReconciler({ locale: this._locale(), initialMemoryEpoch }),
    metrics = new TurnMetricsTracker({ monoNow: this._monoNow }),
    onEvent = null,
    onTombstone = null,
    onRedactedReceipt = null,
    onSnapshotRecovered = null,
    onAuthRefresh = null,
    onReconnect = null,
    maxRetries = 4,
    retryDelayMs = 200,
    signal = null,
  }) {
    if (metrics.sentMonoMs === null) metrics.markSent();
    validateMemoryEpochValue(initialMemoryEpoch, 'initialMemoryEpoch');
    if (initialMemoryEpoch !== undefined && reconciler.lastKnownMemoryEpoch === undefined) {
      reconciler.lastKnownMemoryEpoch = initialMemoryEpoch;
    }

    let attempts = 0;
    let authRefreshes = 0;
    let snapshotRecoveries = 0;

    const dispatchApplied = (ev) => {
      metrics.recordRenderedEvent(ev);
      if (ev.tombstone) onTombstone?.(ev);
      if (ev.event_type === 'receipt' && ev.redacted) onRedactedReceipt?.(ev);
      onEvent?.(ev, reconciler, metrics);
    };

    const recoverFromSnapshot = async (snapshotUrl, { authorizedMinRetainedSeq = null } = {}) => {
      const safeUrl = validateSameOriginRelativeUrl(snapshotUrl);
      while (true) {
        const headers = { Accept: 'application/json', ...(await getHeaders()) };
        const snapRes = await this._fetch(safeUrl, {
          method: 'GET',
          headers,
          cache: 'no-store',
          signal,
        });
        if (snapRes.status === 401 || snapRes.status === 409) {
          let errBody = null;
          try {
            errBody = await snapRes.json();
          } catch {
            errBody = null;
          }
          const isStaleSession = snapRes.status === 409 && errBody?.error === 'stale_session';
          if (snapRes.status === 409 && !isStaleSession) {
            const err = new Error('Conflict returned on snapshot recovery (HTTP 409)');
            err.status = 409;
            err.data = errBody;
            throw err;
          }
          if (typeof onAuthRefresh === 'function' && authRefreshes < 2) {
            authRefreshes += 1;
            const refreshed = await onAuthRefresh(snapRes.status, errBody);
            if (refreshed) continue;
          }
          const err = new Error(`Authentication required on snapshot recovery (HTTP ${snapRes.status})`);
          err.status = snapRes.status;
          err.data = errBody;
          throw err;
        }
        if (!snapRes.ok) {
          let errBody = null;
          try {
            errBody = await snapRes.json();
          } catch {
            errBody = null;
          }
          const err = new Error(`Snapshot recovery failed with HTTP ${snapRes.status}`);
          err.status = snapRes.status;
          err.data = errBody;
          throw err;
        }
        const snapJson = await snapRes.json();
        const applied = reconciler.applySnapshot(snapJson, { authorizedMinRetainedSeq });
        snapshotRecoveries += 1;
        for (const ev of applied.updatedInPlace) {
          dispatchApplied(ev);
        }
        for (const ev of applied.newlyApplied) {
          dispatchApplied(ev);
        }
        onSnapshotRecovered?.(snapJson, applied, reconciler, metrics);
        return applied;
      }
    };

    while (!reconciler.terminalReached) {
      if (signal?.aborted) break;
      const afterSeq = reconciler.resumeAfterSeq;
      const url = buildEventsUrl(turnId, afterSeq);
      const baseHeaders = await getHeaders();
      const headers = {
        Accept: 'text/event-stream, application/json',
        'Last-Event-ID': reconciler.resumeLastEventId,
        ...baseHeaders,
      };

      let response;
      try {
        response = await this._fetch(url, {
          method: 'GET',
          headers,
          cache: 'no-store',
          signal,
        });
      } catch (networkErr) {
        if (signal?.aborted) break;
        attempts += 1;
        if (attempts > maxRetries) throw networkErr;
        reconciler.clearBuffer();
        onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: 'network_error' });
        await this._sleep(retryDelayMs * attempts);
        continue;
      }

      // Strict 401 vs 409 handling: only 401 or 409 with `error === 'stale_session'` triggers session handler.
      if (response.status === 401 || response.status === 409) {
        let errBody = null;
        try {
          errBody = await response.json();
        } catch {
          errBody = null;
        }
        const isStaleSession = response.status === 409 && errBody?.error === 'stale_session';
        if (response.status === 409 && !isStaleSession) {
          const err = new Error('Conflict returned on turn events (HTTP 409)');
          err.status = 409;
          err.data = errBody;
          throw err;
        }
        if (typeof onAuthRefresh === 'function' && authRefreshes < 2) {
          authRefreshes += 1;
          const refreshed = await onAuthRefresh(response.status, errBody);
          if (refreshed) {
            reconciler.clearBuffer();
            continue;
          }
        }
        const err = new Error(`Authentication required (HTTP ${response.status})`);
        err.status = response.status;
        err.data = errBody;
        throw err;
      }

      // 410 Gone -> cursor expired or memory_epoch drifted; automatically refetch authorized snapshot (Case #16 / WS0-P0-1)
      if (response.status === 410) {
        let body = null;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        const serverSnapUrl = body?.error?.snapshot_url;
        const authorizedMinRetainedSeq =
          Number.isSafeInteger(body?.error?.min_retained_seq) && body.error.min_retained_seq >= 1
            ? body.error.min_retained_seq
            : null;
        const resolvedSnapUrl = buildSnapshotUrl
          ? buildSnapshotUrl(turnId, serverSnapUrl ? validateSameOriginRelativeUrl(serverSnapUrl) : null)
          : validateSameOriginRelativeUrl(serverSnapUrl);
        await recoverFromSnapshot(resolvedSnapUrl, { authorizedMinRetainedSeq });
        if (reconciler.terminalReached) break;
        attempts += 1;
        if (attempts > maxRetries) break;
        reconciler.clearBuffer();
        onReconnect?.({
          attempt: attempts,
          afterSeq: reconciler.resumeAfterSeq,
          reason: 'cursor_expired_410',
          memoryEpoch: body?.error?.memory_epoch ?? null,
        });
        await this._sleep(retryDelayMs * attempts);
        continue;
      }

      if (!response.ok) {
        let errBody = null;
        try {
          errBody = await response.json();
        } catch {
          errBody = null;
        }
        attempts += 1;
        if (attempts > maxRetries || response.status === 404 || response.status === 400 || response.status === 403) {
          const err = new Error(`Turn events request failed with HTTP ${response.status}`);
          err.status = response.status;
          err.data = errBody;
          throw err;
        }
        reconciler.clearBuffer();
        onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: `http_${response.status}` });
        await this._sleep(retryDelayMs * attempts);
        continue;
      }

      const contentType = (response.headers?.get?.('content-type') || '').toLowerCase();
      if (contentType.includes('text/event-stream')) {
        const parser = new SseFrameParser();
        const decoder = new TextDecoder('utf-8');
        let streamFailed = false;
        const applyFrames = (frames) => {
          const batch = [];
          for (const frame of frames) {
            if (!frame.data) continue;
            const parsed = JSON.parse(frame.data);
            batch.push(...reconciler.ingest(parsed));
          }
          return batch;
        };

        if (response.body && typeof response.body.getReader === 'function') {
          const reader = response.body.getReader();
          while (true) {
            let chunkRes;
            try {
              chunkRes = await reader.read();
            } catch (streamErr) {
              if (signal?.aborted) {
                streamFailed = true;
                break;
              }
              streamFailed = true;
              attempts += 1;
              if (attempts > maxRetries) throw streamErr;
              reconciler.clearBuffer();
              onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: 'stream_interrupted' });
              await this._sleep(retryDelayMs * attempts);
              break;
            }
            if (chunkRes.done) break;
            const text =
              typeof chunkRes.value === 'string'
                ? chunkRes.value
                : decoder.decode(chunkRes.value, { stream: true });
            const applied = applyFrames(parser.feed(text));
            for (const ev of applied) dispatchApplied(ev);
          }
        } else if (response.body && typeof response.body[Symbol.asyncIterator] === 'function') {
          const iterator = response.body[Symbol.asyncIterator]();
          while (true) {
            let step;
            try {
              step = await iterator.next();
            } catch (streamErr) {
              if (signal?.aborted) {
                streamFailed = true;
                break;
              }
              streamFailed = true;
              attempts += 1;
              if (attempts > maxRetries) throw streamErr;
              reconciler.clearBuffer();
              onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: 'stream_interrupted' });
              await this._sleep(retryDelayMs * attempts);
              break;
            }
            if (step.done) break;
            const text =
              typeof step.value === 'string'
                ? step.value
                : decoder.decode(step.value, { stream: true });
            const applied = applyFrames(parser.feed(text));
            for (const ev of applied) dispatchApplied(ev);
          }
        } else if (typeof response.text === 'function') {
          let full;
          try {
            full = await response.text();
          } catch (streamErr) {
            if (signal?.aborted) break;
            streamFailed = true;
            attempts += 1;
            if (attempts > maxRetries) throw streamErr;
            reconciler.clearBuffer();
            onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: 'stream_interrupted' });
            await this._sleep(retryDelayMs * attempts);
            continue;
          }
          const applied = applyFrames(parser.feed(full));
          for (const ev of applied) dispatchApplied(ev);
        }

        if (signal?.aborted) break;
        if (streamFailed) continue;

        // Flush trailing UTF-8 multibyte bytes before finishing SSE parser
        const tail = decoder.decode();
        if (tail) {
          for (const ev of applyFrames(parser.feed(tail))) dispatchApplied(ev);
        }
        for (const ev of applyFrames(parser.finish())) dispatchApplied(ev);

        if (!reconciler.terminalReached) {
          attempts += 1;
          if (attempts > maxRetries) break;
          reconciler.clearBuffer();
          onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: 'stream_eof_before_terminal' });
          await this._sleep(retryDelayMs * attempts);
        }
      } else {
        // JSON TurnEventsReplayResponse
        const data = await response.json();
        const events = Array.isArray(data?.events) ? data.events : [];
        for (const rawEv of events) {
          const applied = reconciler.ingest(rawEv);
          for (const ev of applied) dispatchApplied(ev);
        }
        if (data?.terminal === true || reconciler.terminalReached) break;
        attempts += 1;
        if (attempts > maxRetries) break;
        reconciler.clearBuffer();
        onReconnect?.({ attempt: attempts, afterSeq: reconciler.resumeAfterSeq, reason: 'json_poll_continue' });
        await this._sleep(retryDelayMs);
      }
    }

    return Object.freeze({
      turnId,
      reconciler,
      metrics: metrics.snapshot(),
      snapshotRecoveries,
      authRefreshes,
      terminalReached: reconciler.terminalReached,
    });
  }
}
