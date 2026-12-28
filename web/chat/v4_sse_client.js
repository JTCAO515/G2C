// Go2China v4 Focus-First Architecture — SSE v2 Client, Continuous Cursor Reconciler,
// Re-Auth & Empty Tombstone Handling, 410 Gone Authorized Snapshot Fallback,
// UNKNOWN Action Reconciliation by Original action_id, and Client Monotonic Clock Telemetry.
// Aligned 1:1 with backend/cj_api/lio_v4_turns.py. Pure ES module (browser & Node.js compatible).

import { permitsText } from './public-display.js';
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
  'display_redacted',
  'display_summary',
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
export function normalizeWireEvent(raw, { locale = 'en' } = {}) {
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
    payload = Object.freeze(clone);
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
// Strict Monotonic Sequence Reconciler (exact parity with lio_v4_turns.py)
// ---------------------------------------------------------------------------

export class CursorStreamReconciler {
  constructor({ locale = 'en', initialMemoryEpoch = undefined } = {}) {
    this._locale = normalizeV4Locale(locale);
    this.lastAppliedSeq = 0;
    this.appliedEvents = []; // ordered array of unique applied events
    this._appliedBySeq = new Map(); // seq -> index in appliedEvents
    this._buffered = new Map(); // seq -> out-of-order event awaiting gap fill
    this.duplicateCount = 0;
    this.outOfOrderCount = 0;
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

  /**
   * Ingest one wire event.
   * Returns newly applied contiguous events in strict `seq` order (`1,2,2,4` -> applies `1,2`,
   * holds `4`, resumes `after_seq=2` -> receives `3,4` -> applies `3,4`, total `[1,2,3,4]` once!).
   * Fence upgrades (`tombstone: true` or `redacted: true`) on an already-applied or buffered `seq`
   * overwrite in place and are NEVER silently discarded as duplicates!
   */
  ingest(rawEvent) {
    const event = normalizeWireEvent(rawEvent, { locale: this._locale });

    // In-place privacy fence upgrade for already-applied seq (even after terminal)
    if (this._appliedBySeq.has(event.seq)) {
      const idx = this._appliedBySeq.get(event.seq);
      const prev = this.appliedEvents[idx];
      if ((event.tombstone && !prev.tombstone) || (event.redacted && !prev.redacted)) {
        this.appliedEvents[idx] = event;
        return [event];
      }
      this.duplicateCount += 1;
      return [];
    }

    // In-place privacy fence upgrade for out-of-order buffered seq
    if (this._buffered.has(event.seq)) {
      const prevBuf = this._buffered.get(event.seq);
      if ((event.tombstone && !prevBuf.tombstone) || (event.redacted && !prevBuf.redacted)) {
        this._buffered.set(event.seq, event);
        return [];
      }
      this.duplicateCount += 1;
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
   * - Fail-closed purges pre-window cached events when `minSnapSeq > 1` and `memory_epoch` drifted
   *   or was previously unknown (tombstones non-receipts; preserves SAVED receipts while redacting display).
   * - Updates any already-applied `seq` in place if it became tombstoned or redacted.
   * - Appends unseen retained `seq` values in ascending order without duplicating side effects.
   * - Unconditionally clears `_buffered` so stale pre-snapshot out-of-order entries never linger.
   */
  applySnapshot(snapshot) {
    if (!snapshot || !Array.isArray(snapshot.events)) {
      throw new SseContractError('invalid TurnSnapshotResponse');
    }
    const sorted = snapshot.events
      .map((raw) => normalizeWireEvent(raw, { locale: this._locale }))
      .sort((a, b) => a.seq - b.seq);

    const newlyApplied = [];
    const updatedInPlace = [];

    const snapEpoch = Object.hasOwn(snapshot, 'memory_epoch') ? snapshot.memory_epoch : undefined;
    const epochChangedOrUnknown =
      this.lastKnownMemoryEpoch === undefined ||
      snapEpoch === undefined ||
      !epochsEqual(snapEpoch, this.lastKnownMemoryEpoch);
    const minSnapSeq = sorted.length > 0 ? sorted[0].seq : Number.POSITIVE_INFINITY;
    if (minSnapSeq > 1 && epochChangedOrUnknown) {
      for (let i = 0; i < this.appliedEvents.length; i++) {
        const prev = this.appliedEvents[i];
        if (prev.seq >= minSnapSeq) continue;
        if (prev.event_type === 'receipt') {
          if (!prev.tombstone && !prev.redacted) {
            const redacted = normalizeWireEvent(
              { ...prev, tombstone: false, redacted: true },
              { locale: this._locale },
            );
            this.appliedEvents[i] = redacted;
            updatedInPlace.push(redacted);
          }
        } else if (!prev.tombstone && prev.event_type !== 'status') {
          const tomb = normalizeWireEvent(
            { ...prev, tombstone: true, redacted: false, payload: null },
            { locale: this._locale },
          );
          this.appliedEvents[i] = tomb;
          updatedInPlace.push(tomb);
        }
      }
    }
    if (snapEpoch !== undefined) {
      this.lastKnownMemoryEpoch = snapEpoch;
    }

    for (const ev of sorted) {
      if (this._appliedBySeq.has(ev.seq)) {
        const idx = this._appliedBySeq.get(ev.seq);
        const prev = this.appliedEvents[idx];
        // Actively overwrite with tombstone / redaction if fence changed (never keep stale text!)
        if (ev.tombstone !== prev.tombstone || ev.redacted !== prev.redacted) {
          this.appliedEvents[idx] = ev;
          updatedInPlace.push(ev);
        }
        continue;
      }

      if (this.terminalReached) continue;

      if (ev.seq <= this.lastAppliedSeq) {
        continue;
      }

      this._buffered.delete(ev.seq);
      this.lastAppliedSeq = ev.seq;
      this._appliedBySeq.set(ev.seq, this.appliedEvents.length);
      this.appliedEvents.push(ev);
      newlyApplied.push(ev);
      if (ev.event_type === 'receipt' && ev.payload?.action_id) {
        this._committedActionIds.add(ev.payload.action_id);
      }
      if (TERMINAL_EVENT_TYPES.has(ev.event_type)) {
        this.terminalReached = true;
        this.terminalEventType = ev.event_type;
      }
    }

    // Unconditionally clear out-of-order buffer on snapshot recovery
    this._buffered.clear();

    if (snapshot.status === 'completed' || snapshot.status === 'stopped') {
      this.terminalReached = true;
      if (!this.terminalEventType) {
        this.terminalEventType = snapshot.status === 'completed' ? 'end' : 'stop';
      }
    }

    if (Number.isSafeInteger(snapshot.last_seq) && snapshot.last_seq > this.lastAppliedSeq) {
      this.lastAppliedSeq = snapshot.last_seq;
    }

    return Object.freeze({
      newlyApplied: Object.freeze(newlyApplied),
      updatedInPlace: Object.freeze(updatedInPlace),
      lastAppliedSeq: this.lastAppliedSeq,
      terminalReached: this.terminalReached,
    });
  }

  hasCommittedAction(actionId) {
    return this._committedActionIds.has(actionId);
  }
}

// ---------------------------------------------------------------------------
// Client Monotonic Clock Telemetry (`performance.now()`) — Spec §5 & Case #24/#25
// ---------------------------------------------------------------------------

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
   * IRON RULE:
   * - `status`, tombstones, skeletons, clarify prompts, help cards, unverified or
   *   `provenance_complete === false` events NEVER count toward `tUsefulMs` or `tTextMs`!
   */
  recordRenderedEvent(event, { renderMonoMs = this._monoNow(), kindOverride = null } = {}) {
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

    const payloadKind = kindOverride || event.payload?.kind || event.payload?.ui_kind || null;
    if (payloadKind === 'skeleton') {
      this.skeletonCount += 1;
      return this.snapshot();
    }
    if (payloadKind === 'clarify' || event.payload?.action === 'reselect_required') {
      this.clarifyCount += 1;
      return this.snapshot();
    }
    if (payloadKind === 'help') {
      this.helpCount += 1;
      return this.snapshot();
    }

    if (USEFUL_EVENT_TYPES.has(event.event_type)) {
      const payload = event.payload;
      const hasPayloadKeys = payload !== null && Object.keys(payload).length > 0;
      const textValid =
        !hasPayloadKeys
          ? false
          : Object.hasOwn(payload, 'text')
            ? typeof payload.text === 'string' && payload.text.trim().length > 0 && permitsText(payload.text)
            : true;
      const receiptOutcomeValid =
        event.event_type !== 'receipt' ||
        payload?.outcome === 'SAVED' ||
        payload?.outcome === 'NOT_SAVED';
      const isVerified =
        hasPayloadKeys &&
        payload.verified !== false &&
        payload.provenance_complete !== false &&
        textValid &&
        receiptOutcomeValid;

      if (isVerified) {
        if (event.event_type === 'verified_block') {
          this.verifiedBlockCount += 1;
        }
        if (this.tUsefulMs === null) {
          this.tUsefulMs = elapsed;
        }
        if (this.tTextMs === null && (event.event_type === 'verified_block' || event.event_type === 'proposal')) {
          this.tTextMs = elapsed;
        }
        if (event.event_type === 'receipt' && payload.outcome === 'SAVED' && this.tSaveMs === null) {
          this.tSaveMs = elapsed;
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

    const recoverFromSnapshot = async (snapshotUrl) => {
      const safeUrl = validateSameOriginRelativeUrl(snapshotUrl);
      const headers = { Accept: 'application/json', ...(await getHeaders()) };
      const snapRes = await this._fetch(safeUrl, {
        method: 'GET',
        headers,
        cache: 'no-store',
        signal,
      });
      if (!snapRes.ok) {
        const err = new Error(`Snapshot recovery failed with HTTP ${snapRes.status}`);
        err.status = snapRes.status;
        throw err;
      }
      const snapJson = await snapRes.json();
      const applied = reconciler.applySnapshot(snapJson);
      snapshotRecoveries += 1;
      for (const ev of applied.updatedInPlace) {
        if (ev.tombstone) onTombstone?.(ev);
        if (ev.event_type === 'receipt' && ev.redacted) onRedactedReceipt?.(ev);
      }
      for (const ev of applied.newlyApplied) {
        dispatchApplied(ev);
      }
      onSnapshotRecovered?.(snapJson, applied, reconciler, metrics);
      return applied;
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

      // 410 Gone -> cursor expired; automatically refetch authorized snapshot (Case #16)
      if (response.status === 410) {
        let body = null;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        const serverSnapUrl = body?.error?.snapshot_url;
        const resolvedSnapUrl = buildSnapshotUrl
          ? buildSnapshotUrl(turnId, serverSnapUrl ? validateSameOriginRelativeUrl(serverSnapUrl) : null)
          : validateSameOriginRelativeUrl(serverSnapUrl);
        await recoverFromSnapshot(resolvedSnapUrl);
        if (reconciler.terminalReached) break;
        attempts += 1;
        if (attempts > maxRetries) break;
        reconciler.clearBuffer();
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
