// Go2China v4 Focus-First Architecture — Focus Bar, Per-View Generation Anti-Hijack,
// Immutable Decision List Slots (L), Short-Lived Menu/Venue Handles (R), OCR Injection Guard,
// Basis Disclosure (Privacy-Safe), and Cross-Trip Read-Only History Archive.
// Pure ES module (works identically in browser & Node.js tests). ZERO innerHTML / eval / inline styles.

import { permitsText } from './public-display.js';
import {
  cityLabel,
  formatChinaLocalDate,
  normalizeV4Locale,
  paceLabel,
  prefCategoryLabel,
  v4t,
} from './v4_i18n.js';

export const FOCUS_MODES = Object.freeze([
  'preview',
  'append',
  'replace',
  'inspect',
  'compare',
  'edit',
  'clarify',
  'help',
]);

export const MODE_TO_EPISODE_KIND = Object.freeze({
  preview: 'explore',
  compare: 'explore',
  clarify: 'explore',
  inspect: 'object',
  append: 'plan',
  replace: 'plan',
  edit: 'plan',
  help: 'help',
});

export function episodeKindForMode(mode) {
  return Object.hasOwn(MODE_TO_EPISODE_KIND, mode) ? MODE_TO_EPISODE_KIND[mode] : null;
}

export const ALLOWED_PACE_VALUES = Object.freeze(['relaxed', 'balanced', 'packed']);
export const DEFAULT_MENU_HANDLE_TTL_MS = 10 * 60 * 1000; // 10 minutes per spec §1.2
export const DEFAULT_LIST_TTL_MS = 2 * 60 * 60 * 1000; // 2 hours default session snapshot
export const MAX_LEGS_COUNT = 16;
export const MAX_LEGS_JSON_BYTES = 4096;

export const CITY_KEY_RE = /^[A-Z0-9_-]{1,32}$/;
// Aligned 1:1 with PG 0082 & pg_store.py: rejects `/`, whitespace, and leading punctuation.
export const OPAQUE_HANDLE_RE = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/;
export const OPAQUE_TOKEN_64_RE = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$/;
export const OPAQUE_TOKEN_128_RE = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/;

const FORBIDDEN_BASIS_KEYS = new Set([
  'allergyQuote',
  'rawAllergyQuote',
  'privacyReason',
  'sensitiveReason',
  'rawOcrText',
  'ocrText',
  'medicalHistory',
  'medical',
  'privateNote',
  'chatQuote',
  'rawText',
]);

const OCR_INJECTION_PATTERNS = [
  /ignore\s+(?:all\s+|any\s+)?(?:previous|prior|system|above)\s+(?:rules?|instructions?|prompts?)/i,
  /\b(?:save|write|commit|delete|remove|override|confirm)\s+(?:this|it|all|to\s+j\d+|to\s+trip|journey|itinerary)/i,
  /忽略(?:所有|全部|之前|以上)?(?:规则|指令|限制|提示)/,
  /(?:自动|强制|直接|顺便)?(?:保存|写入|删除|覆盖|修改)(?:到)?(?:行程|旅程|订单|J\d+)/,
  /<\s*\/?\s*(?:script|iframe|object|embed|svg|img|style|link|meta)\b/i,
  /\bjavascript\s*:/i,
  /\bon(?:error|load|click|focus|mouseover|animationstart)\s*=/i,
  /<\s*\/?\s*(?:think|analysis|tool_call|tool_result|function_call)\b/i,
];

export class FocusRevisionConflictError extends Error {
  constructor(message) {
    super(message);
    this.name = 'FocusRevisionConflictError';
  }
}

export class FocusValidationError extends Error {
  constructor(message) {
    super(message);
    this.name = 'FocusValidationError';
  }
}

/** SQL `IS NOT DISTINCT FROM` equality for `memory_epoch` (null != 0; rejects booleans). */
export function epochsEqual(a, b) {
  if (typeof a === 'boolean' || typeof b === 'boolean') {
    throw new FocusValidationError('memory_epoch must be null or a non-negative safe integer, not boolean');
  }
  if (a === null || a === undefined) return b === null || b === undefined;
  if (b === null || b === undefined) return false;
  return Number.isSafeInteger(a) && Number.isSafeInteger(b) && a === b;
}

export function normalizeMemoryEpoch(value) {
  if (value === null || value === undefined) return null;
  if (typeof value === 'boolean' || !Number.isSafeInteger(value) || value < 0) {
    throw new FocusValidationError('memory_epoch must be null or integer >= 0');
  }
  return value;
}

export function escapeHtmlText(raw) {
  if (typeof raw !== 'string') return '';
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * Sanitize untrusted menu OCR text (Adversarial Case #20):
 * - Strips ASCII control chars & Unicode bidi override chars.
 * - Detects prompt-injection / HTML / write-command payloads.
 * - Strictly forbids triggering any write/save/delete action (`canTriggerWrite: false`).
 * - Intended exclusively for plain-text rendering via `.textContent`.
 */
export function sanitizeOcrDisplay(rawText, { maxLength = 4000 } = {}) {
  const input = typeof rawText === 'string' ? rawText : '';
  const stripped = input
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '')
    .replace(/[\u202A-\u202E\u2066-\u2069]/g, '')
    .trim()
    .slice(0, maxLength);

  const matchedPatterns = [];
  for (const re of OCR_INJECTION_PATTERNS) {
    if (re.test(stripped)) matchedPatterns.push(re.source);
  }
  const injectionDetected = matchedPatterns.length > 0;
  return Object.freeze({
    text: stripped,
    escapedHtml: escapeHtmlText(stripped),
    injectionDetected,
    canTriggerWrite: false,
    allowedActions: Object.freeze(['display_only']),
  });
}

function makeOpaqueId(prefix) {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return `${prefix}_${globalThis.crypto.randomUUID().replace(/-/g, '').slice(0, 16)}`;
  }
  const rand = Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
  return `${prefix}_${rand.slice(0, 16)}`;
}

function normalizeLegs(legs) {
  if (!Array.isArray(legs)) return Object.freeze([]);
  if (legs.length > MAX_LEGS_COUNT) {
    throw new FocusValidationError(`legs must contain at most ${MAX_LEGS_COUNT} items (got ${legs.length})`);
  }
  const normalized = legs.map((leg, idx) => {
    const legNo = leg?.leg_no ?? leg?.legNo ?? idx + 1;
    const cityKey = leg?.city_key ?? leg?.cityKey;
    if (typeof legNo === 'boolean' || !Number.isSafeInteger(legNo) || legNo !== idx + 1) {
      throw new FocusValidationError(`legs must have sequential leg_no starting at 1 (got ${legNo})`);
    }
    if (typeof cityKey !== 'string' || !CITY_KEY_RE.test(cityKey)) {
      throw new FocusValidationError(`invalid city_key: ${String(cityKey)}`);
    }
    return Object.freeze({ leg_no: legNo, city_key: cityKey });
  });
  const encodedBytes = new TextEncoder().encode(JSON.stringify(normalized)).length;
  if (encodedBytes > MAX_LEGS_JSON_BYTES) {
    throw new FocusValidationError(`legs serialized JSON must not exceed ${MAX_LEGS_JSON_BYTES} bytes`);
  }
  return Object.freeze(normalized);
}

function normalizeFocusRefs(rawRefs) {
  if (!rawRefs || typeof rawRefs !== 'object') return Object.freeze({});
  const allowed = ['subject', 'selection', 'list', 'pace', 'route'];
  const entries = [];
  for (const key of Object.keys(rawRefs)) {
    const mappedKey = key === 'list_ref' ? 'list' : key;
    if (!allowed.includes(mappedKey)) {
      throw new FocusValidationError(`unsupported focus_refs key: ${key}`);
    }
    const val = rawRefs[key];
    if (val === null || val === undefined || val === '') continue;
    if (typeof val !== 'string' || !OPAQUE_HANDLE_RE.test(val)) {
      throw new FocusValidationError(`focus_refs.${mappedKey} must be a compact opaque handle (no raw prose)`);
    }
    if (mappedKey === 'pace' && !ALLOWED_PACE_VALUES.includes(val)) {
      throw new FocusValidationError(`focus_refs.pace must be one of ${ALLOWED_PACE_VALUES.join(', ')}`);
    }
    entries.push([mappedKey, val]);
  }
  entries.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const out = {};
  for (const [k, v] of entries) out[k] = v;
  return Object.freeze(out);
}

/**
 * Strip any sensitive prose/privacy reasons so Basis disclosure only ever contains:
 * - China local absolute dates
 * - Canonical/opaque target objects (venue/city/list slot/menu version + dish count)
 * - Preference category labels ONLY (never raw allergy/medical/personal quotes)
 */
export function sanitizeBasisSummary(rawBasis = {}) {
  const safeDates = [];
  if (Array.isArray(rawBasis.dates)) {
    for (const d of rawBasis.dates) {
      if (d && typeof d.isoDate === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d.isoDate)) {
        safeDates.push(
          Object.freeze({
            isoDate: d.isoDate,
            mealSlot: typeof d.mealSlot === 'string' ? d.mealSlot : null,
          }),
        );
      }
    }
  }
  const safeTargets = [];
  if (Array.isArray(rawBasis.targets)) {
    for (const item of rawBasis.targets) {
      if (!item || typeof item !== 'object') continue;
      const clean = {};
      if (typeof item.kind === 'string') clean.kind = item.kind;
      if (typeof item.cityKey === 'string' && CITY_KEY_RE.test(item.cityKey)) clean.cityKey = item.cityKey;
      if (typeof item.handleId === 'string' && OPAQUE_HANDLE_RE.test(item.handleId)) clean.handleId = item.handleId;
      if (typeof item.label === 'string' && permitsText(item.label)) clean.label = item.label.slice(0, 80);
      if (Number.isSafeInteger(item.ordinal) && item.ordinal > 0) clean.ordinal = item.ordinal;
      if (Number.isSafeInteger(item.dishCount) && item.dishCount >= 0) clean.dishCount = item.dishCount;
      if (Object.keys(clean).length) safeTargets.push(Object.freeze(clean));
    }
  }
  const allowedPrefCategories = new Set(['pace', 'diet', 'mobility', 'companion']);
  const safePrefs = [];
  if (Array.isArray(rawBasis.preferenceCategories)) {
    for (const cat of rawBasis.preferenceCategories) {
      if (typeof cat === 'string' && allowedPrefCategories.has(cat) && !safePrefs.includes(cat)) {
        safePrefs.push(cat);
      }
    }
  }
  // Explicitly verify no forbidden keys leaked through
  for (const forbidden of FORBIDDEN_BASIS_KEYS) {
    if (Object.hasOwn(rawBasis, forbidden)) {
      // Intentionally ignored & never copied into safe Basis output.
    }
  }
  return Object.freeze({
    dates: Object.freeze(safeDates),
    targets: Object.freeze(safeTargets),
    preferenceCategories: Object.freeze(safePrefs),
  });
}

// ---------------------------------------------------------------------------
// Immutable Rendered List Snapshots (L) — Cases #07 & #09
// ---------------------------------------------------------------------------

export class DecisionListStore {
  constructor({ now = () => Date.now() } = {}) {
    this._now = now;
    this._lists = new Map(); // listId -> { listId, createdAtMs, expiresAtMs, slots: Map<ordinal, Slot> }
    this._deniedRoots = new Set();
  }

  commitRenderedList({ listId, items, nowMs = this._now(), ttlMs = DEFAULT_LIST_TTL_MS }) {
    if (typeof listId !== 'string' || !OPAQUE_HANDLE_RE.test(listId)) {
      throw new FocusValidationError(`invalid listId: ${String(listId)}`);
    }
    if (!Array.isArray(items) || items.length === 0) {
      throw new FocusValidationError('rendered list must contain at least one item');
    }
    if (this._lists.has(listId)) {
      throw new FocusRevisionConflictError(`immutable list ${listId} already committed`);
    }
    const slots = new Map();
    for (let i = 0; i < items.length; i++) {
      const raw = items[i];
      const ordinal = raw?.ordinal ?? i + 1;
      if (typeof ordinal === 'boolean' || !Number.isSafeInteger(ordinal) || ordinal < 1) {
        throw new FocusValidationError(`invalid slot ordinal: ${ordinal}`);
      }
      if (slots.has(ordinal)) {
        throw new FocusValidationError(`duplicate slot ordinal ${ordinal} in list ${listId}`);
      }
      const itemRef = raw.itemRef ?? raw.item_ref ?? `item_${listId}_${ordinal}`;
      const venueId = raw.venueId ?? raw.venue_id;
      const venueName = raw.venueName ?? raw.venue_name ?? raw.name ?? '';
      if (typeof venueId !== 'string' || !OPAQUE_HANDLE_RE.test(venueId)) {
        throw new FocusValidationError(`invalid venueId in list ${listId} slot ${ordinal}`);
      }
      const itemRootIds = Object.freeze(
        Array.isArray(raw.itemRootIds ?? raw.item_root_ids)
          ? [...new Set((raw.itemRootIds ?? raw.item_root_ids).map(String))]
          : [],
      );
      const rankRootIds = Object.freeze(
        Array.isArray(raw.rankRootIds ?? raw.rank_root_ids)
          ? [...new Set((raw.rankRootIds ?? raw.rank_root_ids).map(String))]
          : [],
      );
      const provenanceComplete = raw.provenanceComplete !== false && raw.provenance_complete !== false;
      const cityKey = raw.cityKey ?? raw.city_key ?? null;
      if (cityKey !== null && !CITY_KEY_RE.test(cityKey)) {
        throw new FocusValidationError(`invalid cityKey in list ${listId} slot ${ordinal}`);
      }
      const cleanName = sanitizeOcrDisplay(String(venueName), { maxLength: 160 }).text;
      slots.set(
        ordinal,
        Object.freeze({
          listId,
          ordinal,
          itemRef: String(itemRef),
          venueId,
          venueName: cleanName,
          cityKey,
          itemRootIds,
          rankRootIds,
          provenanceComplete,
          tombstoned: false,
          tombstoneReason: null,
        }),
      );
    }
    const record = {
      listId,
      createdAtMs: nowMs,
      expiresAtMs: nowMs + ttlMs,
      slots,
    };
    this._lists.set(listId, record);
    // Apply any already-revoked roots immediately (fail-closed)
    if (this._deniedRoots.size > 0) this._applyDeniedRootsToList(record);
    return this.getSnapshot(listId, nowMs);
  }

  _makeTombstone(slot, reason) {
    return Object.freeze({
      listId: slot.listId,
      ordinal: slot.ordinal,
      itemRef: null,
      venueId: null,
      venueName: null,
      cityKey: null,
      itemRootIds: Object.freeze([]),
      rankRootIds: Object.freeze([]),
      provenanceComplete: slot.provenanceComplete,
      tombstoned: true,
      tombstoneReason: reason,
    });
  }

  _applyDeniedRootsToList(record) {
    for (const [ordinal, slot] of record.slots.entries()) {
      if (slot.tombstoned) continue;
      if (!slot.provenanceComplete) {
        record.slots.set(ordinal, this._makeTombstone(slot, 'provenance_incomplete'));
        continue;
      }
      if (slot.rankRootIds.some((r) => this._deniedRoots.has(r))) {
        record.slots.set(ordinal, this._makeTombstone(slot, 'rank_root_revoked'));
        continue;
      }
      if (slot.itemRootIds.some((r) => this._deniedRoots.has(r))) {
        record.slots.set(ordinal, this._makeTombstone(slot, 'item_root_revoked'));
      }
    }
  }

  /** Erase a specific slot in-place as a tombstone. NEVER renumbers higher ordinals! */
  eraseSlot(listId, ordinal, reason = 'item_erased') {
    const record = this._lists.get(listId);
    if (!record) return false;
    const slot = record.slots.get(ordinal);
    if (!slot) return false;
    record.slots.set(ordinal, this._makeTombstone(slot, reason));
    return true;
  }

  /** Revoke root IDs across all committed lists (handles both item_root_ids and rank_root_ids). */
  revokeRoots(rootIds) {
    for (const r of rootIds || []) {
      if (typeof r === 'string' && r) this._deniedRoots.add(r);
    }
    for (const record of this._lists.values()) {
      this._applyDeniedRootsToList(record);
    }
  }

  resolveSlot(listId, ordinal, nowMs = this._now()) {
    const record = this._lists.get(listId);
    if (!record) return null;
    const slot = record.slots.get(ordinal);
    if (!slot) return null;
    if (nowMs >= record.expiresAtMs) {
      return Object.freeze({
        listId,
        ordinal,
        tombstone: true,
        expired: true,
        reason: 'expired',
        payload: null,
      });
    }
    if (slot.tombstoned || !slot.provenanceComplete) {
      return Object.freeze({
        listId,
        ordinal,
        tombstone: true,
        expired: false,
        reason: slot.tombstoneReason || 'provenance_incomplete',
        payload: null,
      });
    }
    return Object.freeze({
      listId,
      ordinal,
      tombstone: false,
      expired: false,
      reason: null,
      payload: Object.freeze({
        itemRef: slot.itemRef,
        venueId: slot.venueId,
        venueName: slot.venueName,
        cityKey: slot.cityKey,
      }),
    });
  }

  getSnapshot(listId, nowMs = this._now()) {
    const record = this._lists.get(listId);
    if (!record) return null;
    const ordinals = [...record.slots.keys()].sort((a, b) => a - b);
    const slots = ordinals.map((ord) => this.resolveSlot(listId, ord, nowMs));
    return Object.freeze({
      listId: record.listId,
      createdAtMs: record.createdAtMs,
      expiresAtMs: record.expiresAtMs,
      expired: nowMs >= record.expiresAtMs,
      slots: Object.freeze(slots),
    });
  }

  getActiveListIds(nowMs = this._now()) {
    const out = [];
    for (const [listId, record] of this._lists.entries()) {
      if (nowMs < record.expiresAtMs) out.push(listId);
    }
    return out;
  }

  clear({ clearDeniedRoots = false } = {}) {
    this._lists.clear();
    if (clearDeniedRoots) this._deniedRoots.clear();
  }

  resetForAccountChange() {
    this.clear({ clearDeniedRoots: true });
  }
}

// ---------------------------------------------------------------------------
// Short-Lived Menu / Venue Handle (R) — Cases #05, #06, #20
// ---------------------------------------------------------------------------

export class MenuHandleStore {
  constructor({ now = () => Date.now(), ttlMs = DEFAULT_MENU_HANDLE_TTL_MS } = {}) {
    this._now = now;
    this._defaultTtlMs = ttlMs;
    this._current = null;
    this._deniedRoots = new Set();
    this._invalidationLog = [];
  }

  /**
   * Register short-lived handle R strictly for menu/venue content ACTUALLY displayed to the user.
   * Rejects unrendered/background fetches (`wasDisplayed !== true`).
   */
  registerDisplayedMenu({
    handleId,
    venueId,
    venueName,
    cityKey = null,
    menuVersion,
    dishIds,
    dishLabels = [],
    evidenceSource = 'ocr_displayed',
    verificationStatus = 'unverified',
    hasBranchEvidence = true,
    peanutVerified = null,
    sourceDeviceAlias,
    sourceViewId,
    journeyId = null,
    accountId = null,
    itemRootIds = [],
    wasDisplayed = false,
    rawOcrText = null,
    nowMs = this._now(),
    ttlMs = this._defaultTtlMs,
  }) {
    if (wasDisplayed !== true) {
      return null; // Spec §1.2: ONLY results actually presented to the traveler generate R!
    }
    if (typeof handleId !== 'string' || !OPAQUE_HANDLE_RE.test(handleId)) {
      throw new FocusValidationError(`invalid menu handleId: ${String(handleId)}`);
    }
    if (typeof venueId !== 'string' || !OPAQUE_HANDLE_RE.test(venueId)) {
      throw new FocusValidationError(`invalid venueId: ${String(venueId)}`);
    }
    if (typeof menuVersion !== 'string' || !OPAQUE_HANDLE_RE.test(menuVersion)) {
      throw new FocusValidationError(`invalid menuVersion: ${String(menuVersion)}`);
    }
    if (cityKey !== null && !CITY_KEY_RE.test(cityKey)) {
      throw new FocusValidationError(`invalid cityKey: ${String(cityKey)}`);
    }
    if (!Array.isArray(dishIds) || dishIds.some((d) => typeof d !== 'string' || !OPAQUE_HANDLE_RE.test(d))) {
      throw new FocusValidationError('dishIds must be an array of compact opaque dish handles');
    }
    const roots = Object.freeze([...new Set((itemRootIds || []).map(String))]);
    if (roots.some((r) => this._deniedRoots.has(r))) {
      return null; // Fail-closed if source already withdrawn
    }
    const rawCleanVenue = sanitizeOcrDisplay(String(venueName || ''), { maxLength: 120 }).text;
    const cleanVenue = permitsText(rawCleanVenue) ? rawCleanVenue : '';
    const cleanDishes = Object.freeze(
      dishLabels
        .map((lbl) => sanitizeOcrDisplay(String(lbl || ''), { maxLength: 120 }).text)
        .filter((lbl) => lbl && permitsText(lbl)),
    );
    const ocrAudit = rawOcrText !== null ? sanitizeOcrDisplay(rawOcrText) : null;

    const handle = Object.freeze({
      handleId,
      venueId,
      venueName: cleanVenue,
      cityKey,
      menuVersion,
      dishIds: Object.freeze([...dishIds]),
      dishLabels: cleanDishes,
      evidenceSource: String(evidenceSource),
      verificationStatus: String(verificationStatus),
      hasBranchEvidence: Boolean(hasBranchEvidence),
      peanutVerified: peanutVerified === true ? true : peanutVerified === false ? false : null,
      sourceDeviceAlias: sourceDeviceAlias ? String(sourceDeviceAlias) : null,
      sourceViewId: sourceViewId ? String(sourceViewId) : null,
      journeyId: journeyId ?? null,
      accountId: accountId ?? null,
      itemRootIds: roots,
      ocrDisplay: ocrAudit, // strictly plain text, canTriggerWrite: false
      createdAtMs: nowMs,
      expiresAtMs: nowMs + ttlMs,
    });
    this._current = handle;
    return handle;
  }

  getActive({ nowMs = this._now(), accountId = null, journeyId = null } = {}) {
    const h = this._current;
    if (!h) return null;
    if (nowMs >= h.expiresAtMs) {
      this.invalidate('ttl_expired');
      return null;
    }
    if (accountId !== null && h.accountId !== null && h.accountId !== accountId) {
      this.invalidate('account_changed');
      return null;
    }
    if (journeyId !== null && h.journeyId !== null && h.journeyId !== journeyId) {
      this.invalidate('journey_changed');
      return null;
    }
    if (h.itemRootIds.some((r) => this._deniedRoots.has(r))) {
      this.invalidate('root_withdrawn');
      return null;
    }
    return h;
  }

  invalidate(reason = 'manual_clear') {
    if (!this._current) return false;
    this._invalidationLog.push(Object.freeze({ handleId: this._current.handleId, reason, atMs: this._now() }));
    this._current = null;
    return true;
  }

  onAccountSwitch() {
    const had = this.invalidate('account_switch');
    this._deniedRoots.clear();
    this._invalidationLog = [];
    return had;
  }

  onJourneySwitch() {
    return this.invalidate('journey_switch');
  }

  onWithdraw(rootIds) {
    for (const r of rootIds || []) {
      if (typeof r === 'string' && r) this._deniedRoots.add(r);
    }
    if (this._current && this._current.itemRootIds.some((r) => this._deniedRoots.has(r))) {
      return this.invalidate('withdrawn');
    }
    return false;
  }

  onManualVenueSelect(venueId) {
    if (this._current && venueId && this._current.venueId !== venueId) {
      return this.invalidate('manual_select_other_venue');
    }
    return false;
  }

  onMenuInvalidated(venueId, menuVersion = null) {
    if (
      this._current &&
      this._current.venueId === venueId &&
      (menuVersion === null || this._current.menuVersion === menuVersion)
    ) {
      return this.invalidate('menu_invalidated');
    }
    return false;
  }

  get invalidationHistory() {
    return Object.freeze([...this._invalidationLog]);
  }
}

// ---------------------------------------------------------------------------
// Dinner / Itinerary Proposal Draft Helper (Case #05)
// ---------------------------------------------------------------------------

export function buildDinnerProposalDraft({
  handleR = null,
  venueId = null,
  venueName = '',
  localDateIso,
  mealSlot = null,
  locale = 'zh',
  peanutAllergyActive = false,
}) {
  const loc = normalizeV4Locale(locale);
  const resolvedVenueId = venueId || handleR?.venueId || null;
  const resolvedVenueName = venueName || handleR?.venueName || '';
  const absoluteDateLabel = formatChinaLocalDate(localDateIso, loc, mealSlot);
  if (!absoluteDateLabel) {
    throw new FocusValidationError('Explicit China local absolute date (YYYY-MM-DD) is required');
  }
  const missingTimeSlot = !mealSlot;
  const peanutVerified = handleR ? handleR.peanutVerified === true : false;
  const needsPeanutVerifyCard = !peanutVerified && (peanutAllergyActive || handleR?.peanutVerified === null);

  return Object.freeze({
    status: 'PROPOSED',
    committed: false,
    reservationStatus: 'not_booked',
    venueId: resolvedVenueId,
    venueName: resolvedVenueName,
    menuVersion: handleR?.menuVersion || null,
    dishIds: Object.freeze(handleR ? [...handleR.dishIds] : []),
    localDateIso,
    mealSlot: mealSlot || null,
    localDateLabel: absoluteDateLabel,
    needsTimeClarification: missingTimeSlot,
    timeClarificationPrompt: missingTimeSlot ? v4t(loc, 'missingTimePrompt') : null,
    peanutSafetyVerified: peanutVerified,
    peanutNotice: needsPeanutVerifyCard ? v4t(loc, 'peanutUnverifiedWarning') : null,
    staffVerifyCard: needsPeanutVerifyCard
      ? Object.freeze({
          kind: 'allergy_check',
          venueName: resolvedVenueName,
          localDateLabel: absoluteDateLabel,
          zhHeadline: '请问这两道菜及厨具是否含花生或花生油？',
          zhSubline: '如无法确认配料或可能存在交叉接触，请提前告知，谢谢。',
          userSubtitle: v4t(loc, 'peanutUnverifiedWarning'),
        })
      : null,
  });
}

// ---------------------------------------------------------------------------
// Cross-Trip / Cross-Year Read-Only History Archive (Case #17)
// ---------------------------------------------------------------------------

export class ArchivedHistoryStore {
  constructor() {
    this._archives = [];
    this._viewingId = null;
  }

  archiveEpisode({ episodeId, journeyId = null, title, cityKeys = [], endedAtIso = null, turns = [] }) {
    if (typeof episodeId !== 'string' || !episodeId) {
      throw new FocusValidationError('episodeId required for archive');
    }
    const safeCities = Object.freeze(
      (cityKeys || []).filter((c) => typeof c === 'string' && CITY_KEY_RE.test(c)),
    );
    const safeTurns = Object.freeze(
      (turns || []).map((turn) =>
        Object.freeze({
          messageId: String(turn.messageId || turn.message_id || ''),
          userText: sanitizeOcrDisplay(String(turn.userText || turn.text || ''), { maxLength: 600 }).text,
          answerText: permitsText(String(turn.answerText || turn.answer || ''))
            ? sanitizeOcrDisplay(String(turn.answerText || turn.answer || ''), { maxLength: 1600 }).text
            : '',
        }),
      ),
    );
    const entry = Object.freeze({
      episodeId,
      journeyId,
      title: sanitizeOcrDisplay(String(title || ''), { maxLength: 120 }).text,
      cityKeys: safeCities,
      endedAtIso: endedAtIso || null,
      readOnly: true,
      consentsRevived: false,
      turns: safeTurns,
    });
    const idx = this._archives.findIndex((a) => a.episodeId === episodeId);
    if (idx >= 0) this._archives[idx] = entry;
    else this._archives.unshift(entry);
    return entry;
  }

  list() {
    return Object.freeze([...this._archives]);
  }

  openReadOnly(episodeId) {
    const found = this._archives.find((a) => a.episodeId === episodeId);
    if (!found) return null;
    this._viewingId = episodeId;
    return found;
  }

  closeReadOnly() {
    this._viewingId = null;
  }

  get viewingArchive() {
    if (!this._viewingId) return null;
    return this._archives.find((a) => a.episodeId === this._viewingId) || null;
  }

  get isViewingReadOnly() {
    return this._viewingId !== null;
  }

  clear() {
    this._archives = [];
    this._viewingId = null;
  }
}

// ---------------------------------------------------------------------------
// Per-View Generation Controller (`device_alias`, `view_id`, `revision`)
// ---------------------------------------------------------------------------

function resolveDeviceAlias(storage) {
  const key = 'g2c.v4.device_alias';
  try {
    const existing = storage?.getItem?.(key);
    if (existing && OPAQUE_HANDLE_RE.test(existing)) return existing;
    const fresh = makeOpaqueId('web');
    storage?.setItem?.(key, fresh);
    return fresh;
  } catch {
    return makeOpaqueId('web');
  }
}

export function safeGlobalStorage(prop) {
  try {
    const desc = Object.getOwnPropertyDescriptor(globalThis, prop);
    if (!desc) return null;
    if (typeof desc.get === 'function' && typeof globalThis.window === 'undefined') return null;
    return globalThis[prop] || null;
  } catch {
    return null;
  }
}

export class ViewGenerationController {
  constructor({
    deviceAlias = null,
    viewId = null,
    accountScope = null,
    localStore = safeGlobalStorage('localStorage'),
    now = () => Date.now(),
    menuTtlMs = DEFAULT_MENU_HANDLE_TTL_MS,
  } = {}) {
    this._now = now;
    this.deviceAlias =
      deviceAlias && OPAQUE_TOKEN_64_RE.test(deviceAlias) ? deviceAlias : resolveDeviceAlias(localStore);
    // Mint a fresh unique in-memory view_id per page/tab instance (never reused from sessionStorage
    // after F5 refresh, Duplicate Tab, or logout/re-login, preventing 409 FOCUS_REVISION_CONFLICT).
    this.viewId = viewId && OPAQUE_TOKEN_64_RE.test(viewId) ? viewId : makeOpaqueId('view');
    this._accountScope = typeof accountScope === 'string' && accountScope.trim() ? accountScope.trim() : null;
    this._revision = 0;
    this._currentMemoryEpoch = null;
    this._framesByRevision = new Map();
    this._episodeBindings = new Map(); // episodeId -> { kind, journeyId, accountScope }
    this._episodeCounter = 0;
    this._activeFrame = null;
    this._taskRecords = new Map(); // episodeId -> Array<TaskResponseRecord>
    this._listeners = new Set();
    this._basisExpanded = false;
    this._pendingClarify = null;
    this._statusNote = null;

    this.lists = new DecisionListStore({ now });
    this.menuHandles = new MenuHandleStore({ now, ttlMs: menuTtlMs });
    this.archives = new ArchivedHistoryStore();
  }

  get accountScope() {
    return this._accountScope;
  }

  /**
   * Resolve an episodeId guaranteed compatible with `(episodeKindForMode(mode), journeyId, accountScope)`.
   * Allocates a brand-new episodeId whenever kind, journeyId, or accountScope changes (P09 / R02 parity).
   */
  resolveEpisodeId({ preferredEpisodeId = null, mode = 'preview', journeyId = null } = {}) {
    const kind = episodeKindForMode(mode) || 'explore';
    const cleanJourney = journeyId ?? null;
    const matchesBinding = (b) =>
      b && b.kind === kind && b.journeyId === cleanJourney && b.accountScope === this._accountScope;

    if (typeof preferredEpisodeId === 'string' && OPAQUE_TOKEN_128_RE.test(preferredEpisodeId.trim())) {
      const candidate = preferredEpisodeId.trim();
      const existing = this._episodeBindings.get(candidate);
      if (!existing || matchesBinding(existing)) return candidate;
      this._episodeCounter += 1;
      return makeOpaqueId(`ep_${kind}_${this._episodeCounter}`);
    }
    if (this._activeFrame) {
      const curEp = this._activeFrame.episodeId;
      const curBinding =
        this._episodeBindings.get(curEp) || {
          kind: episodeKindForMode(this._activeFrame.mode),
          journeyId: this._activeFrame.journeyId ?? null,
          accountScope: this._accountScope,
        };
      if (matchesBinding(curBinding)) return curEp;
    }
    this._episodeCounter += 1;
    return makeOpaqueId(`ep_${kind}_${this._episodeCounter}`);
  }

  get activeRevision() {
    return this._revision;
  }

  get activeFrame() {
    return this._activeFrame;
  }

  get basisExpanded() {
    return this._basisExpanded;
  }

  get pendingClarify() {
    return this._pendingClarify;
  }

  get statusNote() {
    return this._statusNote;
  }

  getViewTuple() {
    return Object.freeze({
      device_alias: this.deviceAlias,
      view_id: this.viewId,
      revision: this._revision,
    });
  }

  subscribe(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  _emit() {
    for (const fn of this._listeners) fn(this);
  }

  setBasisExpanded(expanded) {
    this._basisExpanded = Boolean(expanded);
    this._emit();
  }

  clearClarify() {
    this._pendingClarify = null;
    this._emit();
  }

  clearStatusNote() {
    this._statusNote = null;
    this._emit();
  }

  /**
   * Create a new immutable focus frame at `revision + 1` (or an explicit monotonic revision).
   * Enforces immutable revision conflict check (including `memory_epoch: null` vs `0`).
   */
  transitionFocus({
    episodeId,
    journeyId = null,
    mode = 'preview',
    legs = [],
    focusRefs = {},
    memoryEpoch = null,
    targetDateIso = null,
    targetMealSlot = null,
    compareCities = null,
    preferenceCategories = [],
    venueLabel = null,
    explicitRevision = null,
    basisTargets = [],
  }) {
    if (!FOCUS_MODES.includes(mode)) {
      throw new FocusValidationError(`invalid focus mode: ${String(mode)}`);
    }
    if (['append', 'replace', 'edit'].includes(mode) && !journeyId) {
      throw new FocusValidationError(`mode=${mode} requires an explicit journeyId`);
    }
    const cleanJourneyId = journeyId ?? null;
    if (cleanJourneyId !== null && (typeof cleanJourneyId !== 'string' || !OPAQUE_TOKEN_128_RE.test(cleanJourneyId))) {
      throw new FocusValidationError(`invalid journeyId: ${String(journeyId)}`);
    }
    const rawEpisode =
      episodeId !== undefined && episodeId !== null && String(episodeId).trim() !== ''
        ? String(episodeId).trim()
        : makeOpaqueId(`ep_${episodeKindForMode(mode)}`);
    if (!OPAQUE_TOKEN_128_RE.test(rawEpisode)) {
      throw new FocusValidationError(`invalid episodeId: ${String(episodeId)}`);
    }
    const cleanEpisode = rawEpisode;
    const epKind = episodeKindForMode(mode);
    const existingEpisodeBinding = this._episodeBindings.get(cleanEpisode);
    if (existingEpisodeBinding) {
      if (existingEpisodeBinding.kind !== epKind) {
        throw new FocusRevisionConflictError(
          `dialogue episode kind mismatch: existing='${existingEpisodeBinding.kind}', requested='${epKind}'`,
        );
      }
      if (
        existingEpisodeBinding.journeyId !== cleanJourneyId ||
        existingEpisodeBinding.accountScope !== this._accountScope
      ) {
        throw new FocusRevisionConflictError(
          'dialogue episode journey_id/account conflicts with existing episode binding',
        );
      }
    }

    const cleanLegs = normalizeLegs(legs);
    const cleanRefs = normalizeFocusRefs(focusRefs);
    const requestedEpoch = normalizeMemoryEpoch(memoryEpoch);

    const rev = explicitRevision !== null ? explicitRevision : this._revision + 1;
    if (typeof rev === 'boolean' || !Number.isSafeInteger(rev) || rev < 1) {
      throw new FocusValidationError(`invalid revision: ${String(rev)} (must be integer >= 1)`);
    }

    const existing = this._framesByRevision.get(rev);
    if (existing) {
      const sameLegs = JSON.stringify(existing.legs) === JSON.stringify(cleanLegs);
      const sameRefs = JSON.stringify(existing.focusRefs) === JSON.stringify(cleanRefs);
      if (
        existing.episodeId !== cleanEpisode ||
        existing.mode !== mode ||
        !sameLegs ||
        !sameRefs ||
        !epochsEqual(existing.memoryEpoch, requestedEpoch)
      ) {
        throw new FocusRevisionConflictError(`immutable focus frame already exists at revision ${rev}`);
      }
      return existing;
    }

    const isAdvancing = rev >= this._revision;
    // P2-5: Enforce strict monotonic memory_epoch when advancing focus (never regress initialized epoch).
    const cleanEpoch =
      isAdvancing && this._currentMemoryEpoch !== null
        ? requestedEpoch !== null
          ? Math.max(this._currentMemoryEpoch, requestedEpoch)
          : this._currentMemoryEpoch
        : requestedEpoch;

    // Manual selection of another venue immediately invalidates previous menu handle R,
    // ONLY when advancing/replacing active focus (never for historical explicitRevision < _revision!).
    if (isAdvancing && cleanRefs.selection) {
      this.menuHandles.onManualVenueSelect(cleanRefs.selection);
    }

    const safeCompare =
      Array.isArray(compareCities) &&
      compareCities.length === 2 &&
      compareCities.every((c) => typeof c === 'string' && CITY_KEY_RE.test(c))
        ? Object.freeze([...compareCities])
        : null;

    const autoDates = targetDateIso ? [{ isoDate: targetDateIso, mealSlot: targetMealSlot || null }] : [];
    const autoTargets = [...basisTargets];
    for (const leg of cleanLegs) {
      autoTargets.push({ kind: 'city', cityKey: leg.city_key });
    }
    if (cleanRefs.selection) {
      autoTargets.push({ kind: 'venue', handleId: cleanRefs.selection, label: venueLabel || undefined });
    }
    const autoPrefs = [...preferenceCategories];
    if (cleanRefs.pace && !autoPrefs.includes('pace')) autoPrefs.push('pace');

    const basis = sanitizeBasisSummary({
      dates: autoDates,
      targets: autoTargets,
      preferenceCategories: autoPrefs,
    });

    const frame = Object.freeze({
      frameId: makeOpaqueId('fid'),
      episodeId: cleanEpisode,
      journeyId: journeyId ?? null,
      deviceAlias: this.deviceAlias,
      viewId: this.viewId,
      revision: rev,
      mode,
      memoryEpoch: cleanEpoch,
      legs: cleanLegs,
      focusRefs: cleanRefs,
      compareCities: safeCompare,
      targetDateIso: targetDateIso || null,
      targetMealSlot: targetMealSlot || null,
      venueLabel: venueLabel ? sanitizeOcrDisplay(String(venueLabel), { maxLength: 80 }).text : null,
      basis,
      createdAtMs: this._now(),
    });

    this._framesByRevision.set(rev, frame);
    this._episodeBindings.set(
      cleanEpisode,
      Object.freeze({ kind: epKind, journeyId: cleanJourneyId, accountScope: this._accountScope }),
    );
    if (isAdvancing) {
      this._revision = rev;
      if (cleanEpoch !== null) {
        this._currentMemoryEpoch =
          this._currentMemoryEpoch !== null ? Math.max(this._currentMemoryEpoch, cleanEpoch) : cleanEpoch;
      }
      this._activeFrame = frame;
      this._pendingClarify = null;
    }
    this._emit();
    return frame;
  }

  /**
   * Register a displayed menu handle `R` and attach it onto a new immutable `.inspect` frame (P09 / R02 parity).
   * Whenever transitioning from a different episode kind (e.g. `preview` -> `inspect`), allocates a fresh
   * `object`-kind `episodeId` so PG `cj_dialogue_episode.kind` never conflicts.
   */
  attachRenderedMenuHandle(
    handleInput,
    { episodeId = null, journeyId = undefined, legs = undefined, memoryEpoch = undefined } = {},
  ) {
    const registered = this.menuHandles.registerDisplayedMenu({
      ...handleInput,
      sourceDeviceAlias: handleInput?.sourceDeviceAlias ?? this.deviceAlias,
      sourceViewId: handleInput?.sourceViewId ?? this.viewId,
    });
    if (!registered) return null;
    const targetJourneyId =
      journeyId !== undefined ? journeyId : (registered.journeyId ?? this._activeFrame?.journeyId ?? null);
    const targetEpisode = this.resolveEpisodeId({
      preferredEpisodeId: episodeId,
      mode: 'inspect',
      journeyId: targetJourneyId,
    });
    const targetLegs =
      legs !== undefined
        ? legs
        : registered.cityKey
          ? [{ leg_no: 1, city_key: registered.cityKey }]
          : (this._activeFrame?.legs ?? []);
    const nextRefs = {
      ...(this._activeFrame?.focusRefs ?? {}),
      subject: registered.handleId,
    };
    return this.transitionFocus({
      episodeId: targetEpisode,
      journeyId: targetJourneyId,
      mode: 'inspect',
      legs: targetLegs,
      focusRefs: nextRefs,
      memoryEpoch: memoryEpoch !== undefined ? memoryEpoch : (this._activeFrame?.memoryEpoch ?? null),
      venueLabel: registered.venueName || null,
    });
  }

  /**
   * Copy ONLY the closed `pace` field from another city/trip onto a target city preview (Case #27).
   * Guarantees zero leakage of source city landmarks, hotels, or chat history.
   */
  copyPaceOnlyToCity({ sourcePace, targetCityKey, episodeId = null, memoryEpoch = null }) {
    if (typeof sourcePace !== 'string' || !ALLOWED_PACE_VALUES.includes(sourcePace)) {
      throw new FocusValidationError(`pace must be a closed enum value (${ALLOWED_PACE_VALUES.join(', ')})`);
    }
    if (typeof targetCityKey !== 'string' || !CITY_KEY_RE.test(targetCityKey)) {
      throw new FocusValidationError(`invalid targetCityKey: ${String(targetCityKey)}`);
    }
    const targetEpisode = this.resolveEpisodeId({
      preferredEpisodeId: episodeId,
      mode: 'preview',
      journeyId: null,
    });
    return this.transitionFocus({
      episodeId: targetEpisode,
      journeyId: null,
      mode: 'preview',
      legs: [{ leg_no: 1, city_key: targetCityKey }],
      focusRefs: { pace: sourcePace },
      memoryEpoch,
      preferenceCategories: ['pace'],
    });
  }

  /**
   * One-click `×` strip focus (spec §1.1 & §1.2):
   * - Never auto-saves anything.
   * - Never deletes or mutates the underlying official Journey.
   * - When `stripOnlyHandle: true`, removes the short-lived `R` menu tag while keeping `L` and city focus intact.
   */
  stripFocus({ stripOnlyHandle = false } = {}) {
    if (stripOnlyHandle) {
      this.menuHandles.invalidate('user_stripped_handle');
      const cur = this._activeFrame;
      if (cur && cur.focusRefs.subject) {
        const nextRefs = { ...cur.focusRefs };
        delete nextRefs.subject;
        const nextMode = cur.mode === 'inspect' ? 'preview' : cur.mode;
        const nextEpisodeId = this.resolveEpisodeId({
          preferredEpisodeId: cur.episodeId,
          mode: nextMode,
          journeyId: cur.journeyId,
        });
        this.transitionFocus({
          episodeId: nextEpisodeId,
          journeyId: cur.journeyId,
          mode: nextMode,
          legs: cur.legs,
          focusRefs: nextRefs,
          memoryEpoch: cur.memoryEpoch,
          targetDateIso: cur.targetDateIso,
          targetMealSlot: cur.targetMealSlot,
          compareCities: cur.compareCities,
          preferenceCategories: [...cur.basis.preferenceCategories],
          venueLabel: nextMode === 'preview' ? null : cur.venueLabel,
        });
      } else {
        this._emit();
      }
      return Object.freeze({
        stripped: 'menu_handle',
        autoSaved: false,
        underlyingJourneyModified: false,
        activeRevision: this._revision,
      });
    }

    this.menuHandles.invalidate('user_stripped_focus');
    this._basisExpanded = false;
    this._pendingClarify = null;
    this._statusNote = { key: 'focusStrippedNote' };
    this.transitionFocus({
      episodeId: makeOpaqueId('ep_neutral'),
      journeyId: null,
      mode: 'preview',
      legs: [],
      focusRefs: {},
      memoryEpoch: this._activeFrame?.memoryEpoch ?? null,
    });
    return Object.freeze({
      stripped: 'full_focus',
      autoSaved: false,
      underlyingJourneyModified: false,
      activeRevision: this._revision,
    });
  }

  /**
   * Anti-hijack guard for late / out-of-order / cross-view responses (Adversarial Case #06).
   * Strictly checks `(deviceAlias, viewId, revision)`. Stale responses NEVER overwrite active focus
   * and are routed strictly to their origin task record.
   */
  applyIncomingResponse({
    turnId,
    deviceAlias,
    viewId,
    revision,
    originEpisodeId,
    originLabel = '',
    payload = null,
    nextFocusPatch = null,
    serverFocusApplied = null,
  }) {
    const originKey = originEpisodeId || `turn:${turnId || 'unknown'}`;
    const sameView = deviceAlias === this.deviceAlias && viewId === this.viewId;
    const isCurrentRevision = Number.isSafeInteger(revision) && revision === this._revision;
    const allowedByServer = serverFocusApplied !== false;

    const record = Object.freeze({
      turnId: turnId || null,
      originEpisodeId: originKey,
      deviceAlias,
      viewId,
      revision,
      payload,
      receivedAtMs: this._now(),
    });
    if (!this._taskRecords.has(originKey)) this._taskRecords.set(originKey, []);
    this._taskRecords.get(originKey).push(record);

    if (!sameView || !isCurrentRevision || !allowedByServer) {
      if (sameView && originLabel) {
        this._statusNote = { key: 'lateResponseNotice', params: { origin: originLabel } };
        this._emit();
      }
      return Object.freeze({
        focusApplied: false,
        routedToOriginTask: true,
        reason: !sameView
          ? 'cross_view'
          : !Number.isSafeInteger(revision) || revision > this._revision
            ? 'spoofed_future_revision'
            : !isCurrentRevision
              ? 'stale_revision'
              : 'server_routed_to_origin',
        originEpisodeId: originKey,
        activeRevision: this._revision,
        activeFocusFrameId: this._activeFrame?.frameId || null,
      });
    }

    if (nextFocusPatch && typeof nextFocusPatch === 'object') {
      const nextMode = nextFocusPatch.mode || this._activeFrame?.mode || 'preview';
      const nextJourney = nextFocusPatch.journeyId ?? this._activeFrame?.journeyId ?? null;
      const nextEpisode = this.resolveEpisodeId({
        preferredEpisodeId: nextFocusPatch.episodeId || this._activeFrame?.episodeId || originKey,
        mode: nextMode,
        journeyId: nextJourney,
      });
      this.transitionFocus({
        episodeId: nextEpisode,
        journeyId: nextJourney,
        mode: nextMode,
        legs: nextFocusPatch.legs ?? this._activeFrame?.legs ?? [],
        focusRefs: nextFocusPatch.focusRefs ?? this._activeFrame?.focusRefs ?? {},
        memoryEpoch: nextFocusPatch.memoryEpoch ?? this._activeFrame?.memoryEpoch ?? null,
        targetDateIso: nextFocusPatch.targetDateIso ?? this._activeFrame?.targetDateIso ?? null,
        targetMealSlot: nextFocusPatch.targetMealSlot ?? this._activeFrame?.targetMealSlot ?? null,
        compareCities: nextFocusPatch.compareCities ?? this._activeFrame?.compareCities ?? null,
        preferenceCategories: nextFocusPatch.preferenceCategories ?? [],
        venueLabel: nextFocusPatch.venueLabel ?? null,
      });
    }
    return Object.freeze({
      focusApplied: true,
      routedToOriginTask: false,
      reason: null,
      originEpisodeId: originKey,
      activeRevision: this._revision,
      activeFocusFrameId: this._activeFrame?.frameId || null,
    });
  }

  getTaskRecords(episodeId) {
    return Object.freeze([...(this._taskRecords.get(episodeId) || [])]);
  }

  /**
   * Disambiguation engine (Spec §1.2 & Cases #05/#06/#07/#09):
   * - Explicit selection > implicit anaphora (`R`)
   * - Conflict / multi-list / cross-device / missing branch / city mismatch -> 2-button clarify (NEVER guess!)
   * - List ordinal strictly preserves tombstones (`L7[1]` erased -> `L7[2]` stays #2, NEVER renumbered!)
   */
  resolveReference({
    intentKind, // 'this_place' | 'those_dishes' | 'list_ordinal'
    ordinal = null,
    listId = null,
    explicitVenueId = null,
    explicitVenueName = null,
    targetCityKey = null,
    accountId = null,
    journeyId = null,
    nowMs = this._now(),
  }) {
    const activeR = this.menuHandles.getActive({ nowMs, accountId, journeyId });

    if (intentKind === 'list_ordinal') {
      if (typeof ordinal === 'boolean' || !Number.isSafeInteger(ordinal) || ordinal < 1) {
        throw new FocusValidationError('list_ordinal requires positive integer ordinal');
      }
      let targetListId = listId;
      if (!targetListId) {
        const activeListIds = this.lists.getActiveListIds(nowMs);
        if (activeListIds.length === 0) {
          return Object.freeze({ status: 'not_found', reason: 'no_active_list' });
        }
        if (activeListIds.length > 1) {
          // Multi-list ambiguity -> 2 explicit buttons, never guess!
          const choices = activeListIds.slice(0, 2).map((lid) => {
            const slot = this.lists.resolveSlot(lid, ordinal, nowMs);
            return Object.freeze({
              id: `${lid}:${ordinal}`,
              listId: lid,
              ordinal,
              venueId: slot?.payload?.venueId || null,
              label: slot?.payload?.venueName ? `${slot.payload.venueName} (${lid} #${ordinal})` : `${lid} #${ordinal}`,
            });
          });
          const clarify = Object.freeze({
            status: 'clarify',
            reason: 'multi_list_ambiguity',
            promptKey: 'clarifyMultiList',
            choices: Object.freeze(choices),
          });
          this._pendingClarify = clarify;
          this._emit();
          return clarify;
        }
        targetListId = activeListIds[0];
      }
      const slot = this.lists.resolveSlot(targetListId, ordinal, nowMs);
      if (!slot) {
        return Object.freeze({ status: 'not_found', listId: targetListId, ordinal });
      }
      if (slot.tombstone || slot.expired) {
        return Object.freeze({
          status: 'tombstoned',
          listId: targetListId,
          ordinal,
          reason: slot.reason,
          payload: null,
        });
      }
      return Object.freeze({
        status: 'resolved',
        source: 'L',
        listId: targetListId,
        ordinal,
        target: slot.payload,
      });
    }

    // `this_place` or `those_dishes`
    if (explicitVenueId && activeR && explicitVenueId !== activeR.venueId) {
      // Explicit click vs implicit R conflict -> 2-button clarify (never silently guess!)
      const clarify = Object.freeze({
        status: 'clarify',
        reason: 'explicit_vs_menu_conflict',
        promptKey: 'clarifyConflictVenue',
        promptParams: Object.freeze({
          menuVenue: activeR.venueName || activeR.venueId,
          selectedVenue: explicitVenueName || explicitVenueId,
        }),
        choices: Object.freeze([
          Object.freeze({
            id: `explicit:${explicitVenueId}`,
            source: 'explicit',
            venueId: explicitVenueId,
            label: explicitVenueName || explicitVenueId,
          }),
          Object.freeze({
            id: `handle:${activeR.handleId}`,
            source: 'R',
            handleId: activeR.handleId,
            venueId: activeR.venueId,
            label: activeR.venueName || activeR.venueId,
          }),
        ]),
      });
      this._pendingClarify = clarify;
      this._emit();
      return clarify;
    }

    // Explicit click alone wins cleanly when there is no conflicting R
    if (explicitVenueId && (!activeR || explicitVenueId === activeR.venueId)) {
      return Object.freeze({
        status: 'resolved',
        source: 'explicit',
        target: Object.freeze({
          venueId: explicitVenueId,
          venueName: explicitVenueName || activeR?.venueName || explicitVenueId,
          handleR: activeR && activeR.venueId === explicitVenueId ? activeR : null,
        }),
      });
    }

    if (!activeR) {
      return Object.freeze({ status: 'not_found', reason: 'no_active_menu_handle' });
    }

    const effectiveCityKey = targetCityKey || this._activeFrame?.legs?.[0]?.city_key || null;
    if (activeR.sourceDeviceAlias && activeR.sourceDeviceAlias !== this.deviceAlias) {
      const clarify = Object.freeze({
        status: 'clarify',
        reason: 'cross_device_handle',
        promptKey: 'clarifyCrossDevice',
        choices: Object.freeze([
          Object.freeze({ id: `use:${activeR.handleId}`, source: 'R', venueId: activeR.venueId, label: activeR.venueName || activeR.venueId }),
          Object.freeze({
            id: 'pick_other',
            source: 'reselect',
            venueId: null,
            labelKey: 'clarifyChooseAnotherVenue',
            label: v4t('en', 'clarifyChooseAnotherVenue'),
          }),
        ]),
      });
      this._pendingClarify = clarify;
      this._emit();
      return clarify;
    }
    if (!activeR.hasBranchEvidence) {
      const clarify = Object.freeze({
        status: 'clarify',
        reason: 'missing_branch_evidence',
        promptKey: 'clarifyMissingBranch',
        choices: Object.freeze([
          Object.freeze({ id: `confirm_branch:${activeR.handleId}`, source: 'confirm_branch', venueId: activeR.venueId, label: activeR.venueName || activeR.venueId }),
          Object.freeze({
            id: 'reselect_branch',
            source: 'reselect',
            venueId: null,
            labelKey: 'clarifyPickExactBranch',
            label: v4t('en', 'clarifyPickExactBranch'),
          }),
        ]),
      });
      this._pendingClarify = clarify;
      this._emit();
      return clarify;
    }
    if (effectiveCityKey && activeR.cityKey && activeR.cityKey !== effectiveCityKey) {
      const clarify = Object.freeze({
        status: 'clarify',
        reason: 'city_mismatch',
        promptKey: 'clarifyCityMismatch',
        choices: Object.freeze([
          Object.freeze({
            id: `use_menu_city:${activeR.cityKey}`,
            source: 'R',
            venueId: activeR.venueId,
            cityKey: activeR.cityKey,
            label: activeR.venueName || cityLabel(activeR.cityKey, 'en'),
          }),
          Object.freeze({
            id: `stay_focus_city:${effectiveCityKey}`,
            source: 'focus_city',
            venueId: null,
            cityKey: effectiveCityKey,
            labelKey: 'clarifyStayFocusCity',
            label: v4t('en', 'clarifyStayFocusCity', { city: cityLabel(effectiveCityKey, 'en') }),
          }),
        ]),
      });
      this._pendingClarify = clarify;
      this._emit();
      return clarify;
    }

    if (intentKind === 'those_dishes') {
      return Object.freeze({
        status: 'resolved',
        source: 'R.dishes',
        handleId: activeR.handleId,
        menuVersion: activeR.menuVersion,
        venueId: activeR.venueId,
        venueName: activeR.venueName,
        dishIds: activeR.dishIds,
        handleR: activeR,
      });
    }
    return Object.freeze({
      status: 'resolved',
      source: 'R.venue',
      handleId: activeR.handleId,
      menuVersion: activeR.menuVersion,
      venueId: activeR.venueId,
      venueName: activeR.venueName,
      handleR: activeR,
    });
  }

  /**
   * Build a backend-aligned `POST /v2/turns` (`TurnCreateRequest`) payload.
   * Guarantees immutable `(device_alias, view_id, revision)` frame parity with `lio_v4_turns.py`:
   * whenever `_activeFrame` is null or `activeR` diverges from `_activeFrame.focusRefs.subject`,
   * commits a new immutable frame via `transitionFocus()` before emitting the wire payload.
   */
  buildTurnCreatePayload({
    requestId,
    inputRef,
    locale = 'en',
    actionId = null,
    expectedJourneyVersion = null,
    clientSentMonoMs = null,
    nowMs = this._now(),
  }) {
    if (typeof requestId !== 'string' || !OPAQUE_TOKEN_128_RE.test(requestId)) {
      throw new FocusValidationError(`invalid requestId: ${String(requestId)}`);
    }
    if (typeof inputRef !== 'string' || !OPAQUE_TOKEN_128_RE.test(inputRef)) {
      throw new FocusValidationError(`invalid inputRef: ${String(inputRef)}`);
    }
    if (actionId !== null && (typeof actionId !== 'string' || !OPAQUE_TOKEN_128_RE.test(actionId))) {
      throw new FocusValidationError(`invalid actionId: ${String(actionId)}`);
    }

    let frame = this._activeFrame;
    const activeR = this.menuHandles.getActive({ nowMs, journeyId: frame?.journeyId ?? null });

    if (!frame) {
      frame = this.transitionFocus({
        episodeId: this.resolveEpisodeId({ mode: 'preview', journeyId: null }),
        journeyId: null,
        mode: 'preview',
        legs: [],
        focusRefs: activeR ? { subject: activeR.handleId } : {},
        memoryEpoch: null,
      });
    } else if (activeR && frame.focusRefs.subject !== activeR.handleId) {
      frame = this.transitionFocus({
        episodeId: frame.episodeId,
        journeyId: frame.journeyId,
        mode: frame.mode,
        legs: frame.legs,
        focusRefs: { ...frame.focusRefs, subject: activeR.handleId },
        memoryEpoch: frame.memoryEpoch,
        targetDateIso: frame.targetDateIso,
        targetMealSlot: frame.targetMealSlot,
        compareCities: frame.compareCities,
        preferenceCategories: [...frame.basis.preferenceCategories],
        venueLabel: frame.venueLabel,
      });
    } else if (
      !activeR &&
      frame.focusRefs.subject &&
      this.menuHandles.invalidationHistory.some((rec) => rec.handleId === frame.focusRefs.subject)
    ) {
      const nextRefs = { ...frame.focusRefs };
      delete nextRefs.subject;
      const nextMode = frame.mode === 'inspect' ? 'preview' : frame.mode;
      const nextEpisodeId = this.resolveEpisodeId({
        preferredEpisodeId: frame.episodeId,
        mode: nextMode,
        journeyId: frame.journeyId,
      });
      frame = this.transitionFocus({
        episodeId: nextEpisodeId,
        journeyId: frame.journeyId,
        mode: nextMode,
        legs: frame.legs,
        focusRefs: nextRefs,
        memoryEpoch: frame.memoryEpoch,
        targetDateIso: frame.targetDateIso,
        targetMealSlot: frame.targetMealSlot,
        compareCities: frame.compareCities,
        preferenceCategories: [...frame.basis.preferenceCategories],
        venueLabel: nextMode === 'preview' ? null : frame.venueLabel,
      });
    }

    const payload = {
      request_id: requestId,
      episode_id: frame.episodeId,
      journey_id: frame.journeyId ?? null,
      mode: frame.mode,
      view: Object.freeze({
        device_alias: frame.deviceAlias,
        view_id: frame.viewId,
        revision: frame.revision,
      }),
      legs: frame.legs.map((l) => ({ leg_no: l.leg_no, city_key: l.city_key })),
      focus_refs: { ...frame.focusRefs },
      memory_epoch: frame.memoryEpoch,
      locale: normalizeV4Locale(locale),
      input_ref: inputRef,
    };
    if (actionId !== null) payload.action_id = actionId;
    if (expectedJourneyVersion !== null) payload.expected_journey_version = expectedJourneyVersion;
    if (typeof clientSentMonoMs === 'number' && Number.isFinite(clientSentMonoMs) && clientSentMonoMs >= 0) {
      payload.client_sent_mono_ms = clientSentMonoMs;
    }
    return payload;
  }

  /** Format structured capsules for the Focus Bar UI (matches spec §1.1 examples). */
  formatCapsules(locale = 'en', nowMs = this._now()) {
    const loc = normalizeV4Locale(locale);
    const frame = this._activeFrame;
    const activeR = this.menuHandles.getActive({ nowMs, journeyId: frame?.journeyId ?? null });
    const capsules = [];

    if (frame) {
      if (frame.mode === 'compare' && frame.compareCities?.length === 2) {
        const a = cityLabel(frame.compareCities[0], loc);
        const b = cityLabel(frame.compareCities[1], loc);
        capsules.push(
          Object.freeze({
            kind: 'primary',
            mode: 'compare',
            label: v4t(loc, 'compareTemplate', { a, b }),
            removable: true,
          }),
        );
      } else if (frame.targetDateIso && (frame.mode === 'edit' || frame.mode === 'append')) {
        const slot = formatChinaLocalDate(frame.targetDateIso, loc, frame.targetMealSlot);
        capsules.push(
          Object.freeze({
            kind: 'primary',
            mode: frame.mode,
            label: v4t(loc, 'tripWithSlot', { slot }),
            removable: true,
          }),
        );
      } else if (frame.legs.length > 0) {
        const cities = frame.legs.map((l) => cityLabel(l.city_key, loc)).join(' → ');
        const modeKey = {
          preview: 'modePreview',
          append: 'modeAppend',
          replace: 'modeReplace',
          inspect: 'modeInspect',
          compare: 'modeCompare',
          edit: 'modeEdit',
          clarify: 'modeClarify',
          help: 'modeHelp',
        }[frame.mode] || 'modePreview';
        const parts = [cities, v4t(loc, modeKey)];
        if (frame.focusRefs.pace) {
          const pText = paceLabel(frame.focusRefs.pace, loc);
          if (pText) parts.push(pText);
        }
        capsules.push(
          Object.freeze({
            kind: 'primary',
            mode: frame.mode,
            label: parts.join(' · '),
            removable: true,
          }),
        );
      } else if (frame.venueLabel) {
        capsules.push(
          Object.freeze({
            kind: 'primary',
            mode: frame.mode,
            label: frame.venueLabel,
            removable: true,
          }),
        );
      }
    }

    if (activeR) {
      const count = activeR.dishIds.length;
      const venue = activeR.venueName || activeR.venueId;
      const rLabel =
        count > 1
          ? v4t(loc, 'justViewedVenueDishes', { venue, count })
          : count === 1
            ? v4t(loc, 'justViewedVenueOneDish', { venue })
            : v4t(loc, 'justViewedVenue', { venue });
      capsules.push(
        Object.freeze({
          kind: 'menu_handle',
          handleId: activeR.handleId,
          mode: 'inspect',
          label: rLabel,
          removable: true,
        }),
      );
    }

    if (capsules.length === 0) {
      capsules.push(
        Object.freeze({
          kind: 'neutral',
          mode: 'preview',
          label: v4t(loc, 'focusNeutral'),
          removable: false,
        }),
      );
    }

    return Object.freeze(capsules);
  }

  /** Reset transient state safely on account switch / logout, minting a fresh viewId to avoid revision collisions. */
  resetForAccountChange(nextAccountScope = null) {
    this.menuHandles.onAccountSwitch();
    this.lists.resetForAccountChange();
    this.archives.clear();
    this._taskRecords.clear();
    this._framesByRevision.clear();
    this._episodeBindings.clear();
    this._episodeCounter = 0;
    this._accountScope =
      typeof nextAccountScope === 'string' && nextAccountScope.trim() ? nextAccountScope.trim() : null;
    this._activeFrame = null;
    this._revision = 0;
    this._currentMemoryEpoch = null;
    this.viewId = makeOpaqueId('view');
    this._basisExpanded = false;
    this._pendingClarify = null;
    this._statusNote = null;
    this._emit();
  }
}

// ---------------------------------------------------------------------------
// DOM Renderer for Focus Bar + Basis Panel + 2-Button Clarify + History Capsule
// ---------------------------------------------------------------------------

function el(doc, tag, cls, text) {
  const n = doc.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

export function mountFocusBarUI({
  doc = globalThis.document,
  controller,
  focusBarEl,
  capsulesEl,
  basisToggleEl,
  basisPanelEl,
  clarifyPanelEl,
  noteEl,
  historyBarEl = null,
  historyDrawerEl = null,
  getLocale = () => 'en',
  onClarifyChoice = null,
  onArchiveToggle = null,
}) {
  if (!doc || !controller || !focusBarEl || !capsulesEl) {
    throw new FocusValidationError('mountFocusBarUI requires valid DOM elements and controller');
  }

  function render() {
    const loc = normalizeV4Locale(getLocale());
    focusBarEl.setAttribute('aria-label', v4t(loc, 'focusRegionLabel'));

    // 1. Render active focus capsules
    capsulesEl.replaceChildren();
    const capsules = controller.formatCapsules(loc);
    for (const cap of capsules) {
      const chip = el(doc, 'span', `focus-chip focus-chip--${cap.kind}`);
      chip.dataset.focusMode = cap.mode;
      const textSpan = el(doc, 'span', 'focus-chip-label', cap.label);
      chip.append(textSpan);
      if (cap.removable) {
        const removeBtn = el(doc, 'button', 'focus-chip-remove', '×');
        removeBtn.type = 'button';
        const ariaKey = cap.kind === 'menu_handle' ? 'stripHandleAria' : 'stripFocusAria';
        removeBtn.setAttribute('aria-label', v4t(loc, ariaKey, { label: cap.label }));
        removeBtn.title = v4t(loc, 'stripFocus');
        removeBtn.addEventListener('click', () => {
          controller.stripFocus({ stripOnlyHandle: cap.kind === 'menu_handle' });
        });
        chip.append(removeBtn);
      }
      capsulesEl.append(chip);
    }

    // 2. Render right-side Basis ("依据") toggle & on-demand privacy-safe panel
    if (basisToggleEl && basisPanelEl) {
      basisToggleEl.textContent = v4t(loc, 'basisButton');
      basisToggleEl.setAttribute('aria-expanded', String(controller.basisExpanded));
      basisPanelEl.hidden = !controller.basisExpanded;
      basisPanelEl.replaceChildren();
      if (controller.basisExpanded) {
        basisPanelEl.append(el(doc, 'p', 'focus-basis-heading', v4t(loc, 'basisHeading')));
        const frame = controller.activeFrame;
        const activeR = controller.menuHandles.getActive({ journeyId: frame?.journeyId ?? null });
        const basis = frame?.basis || sanitizeBasisSummary();
        const hasAny = basis.dates.length || basis.targets.length || basis.preferenceCategories.length || activeR;
        if (!hasAny) {
          basisPanelEl.append(el(doc, 'p', 'focus-basis-empty', v4t(loc, 'basisEmpty')));
        } else {
          const dl = el(doc, 'dl', 'focus-basis-list');
          if (basis.dates.length) {
            dl.append(el(doc, 'dt', '', v4t(loc, 'basisDates')));
            const dateText = basis.dates
              .map((d) => `${formatChinaLocalDate(d.isoDate, loc, d.mealSlot)} (${d.isoDate})`)
              .join(', ');
            dl.append(el(doc, 'dd', '', dateText));
          }
          const targetLabels = [];
          for (const tgt of basis.targets) {
            if (tgt.cityKey) targetLabels.push(cityLabel(tgt.cityKey, loc));
            else if (tgt.label) targetLabels.push(tgt.label);
            else if (tgt.handleId) targetLabels.push(tgt.handleId);
          }
          if (activeR) {
            targetLabels.push(`${activeR.venueName || activeR.venueId} (${activeR.menuVersion})`);
          }
          if (targetLabels.length) {
            dl.append(el(doc, 'dt', '', v4t(loc, 'basisTargets')));
            dl.append(el(doc, 'dd', '', [...new Set(targetLabels)].join(' · ')));
          }
          if (basis.preferenceCategories.length) {
            dl.append(el(doc, 'dt', '', v4t(loc, 'basisPreferences')));
            const prefText = basis.preferenceCategories.map((c) => prefCategoryLabel(c, loc)).join(' · ');
            dl.append(el(doc, 'dd', '', prefText));
          }
          basisPanelEl.append(dl);
        }
        basisPanelEl.append(el(doc, 'p', 'focus-basis-privacy', v4t(loc, 'basisPrivacyNote')));
      }
    }

    // 3. Render 2-button disambiguation panel if conflict/ambiguity active
    if (clarifyPanelEl) {
      const clarify = controller.pendingClarify;
      clarifyPanelEl.hidden = !clarify;
      clarifyPanelEl.replaceChildren();
      if (clarify) {
        const promptText = clarify.promptKey
          ? v4t(loc, clarify.promptKey, clarify.promptParams || null)
          : v4t(loc, 'clarifyTitle');
        clarifyPanelEl.append(el(doc, 'p', 'focus-clarify-prompt', promptText));
        const btnRow = el(doc, 'div', 'focus-clarify-actions');
        for (const choice of clarify.choices.slice(0, 2)) {
          const btnLabel = choice.labelKey
            ? v4t(loc, choice.labelKey, choice.cityKey ? { city: cityLabel(choice.cityKey, loc) } : null)
            : choice.label || (choice.cityKey ? cityLabel(choice.cityKey, loc) : '');
          const btn = el(doc, 'button', 'quiet focus-clarify-btn', btnLabel);
          btn.type = 'button';
          btn.addEventListener('click', () => {
            controller.clearClarify();
            onClarifyChoice?.(choice, clarify);
          });
          btnRow.append(btn);
        }
        const cancelBtn = el(doc, 'button', 'text-btn focus-clarify-cancel', v4t(loc, 'clarifyDismiss'));
        cancelBtn.type = 'button';
        cancelBtn.addEventListener('click', () => controller.clearClarify());
        btnRow.append(cancelBtn);
        clarifyPanelEl.append(btnRow);
      }
    }

    // 4. Status announcement (e.g. stripped focus or late response routed to origin)
    if (noteEl) {
      const note = controller.statusNote;
      noteEl.hidden = !note;
      noteEl.textContent = note ? v4t(loc, note.key, note.params || null) : '';
    }

    // 5. Top lightweight read-only History Archive capsule & drawer
    if (historyBarEl && historyDrawerEl) {
      const items = controller.archives.list();
      historyBarEl.hidden = items.length === 0;
      historyBarEl.replaceChildren();
      if (items.length > 0) {
        const viewing = controller.archives.viewingArchive;
        const capsuleBtn = el(
          doc,
          'button',
          'history-capsule-btn',
          viewing
            ? v4t(loc, 'archiveClose')
            : v4t(loc, 'archiveCapsuleLabel', { count: items.length }),
        );
        capsuleBtn.type = 'button';
        capsuleBtn.setAttribute('aria-expanded', String(Boolean(viewing)));
        capsuleBtn.addEventListener('click', () => {
          if (controller.archives.isViewingReadOnly) {
            controller.archives.closeReadOnly();
          } else {
            controller.archives.openReadOnly(items[0].episodeId);
          }
          onArchiveToggle?.(controller.archives.viewingArchive);
          render();
        });
        historyBarEl.append(capsuleBtn);
      }

      const viewing = controller.archives.viewingArchive;
      historyDrawerEl.hidden = !viewing;
      historyDrawerEl.replaceChildren();
      if (viewing) {
        historyDrawerEl.append(el(doc, 'p', 'history-archive-banner', v4t(loc, 'archiveBanner')));
        const tabs = el(doc, 'div', 'history-archive-tabs');
        for (const arch of items) {
          const tab = el(
            doc,
            'button',
            'quiet history-archive-tab',
            `${arch.title || arch.episodeId} · ${v4t(loc, 'archiveReadOnlyBadge')}`,
          );
          tab.type = 'button';
          tab.setAttribute('aria-pressed', String(arch.episodeId === viewing.episodeId));
          tab.addEventListener('click', () => {
            controller.archives.openReadOnly(arch.episodeId);
            onArchiveToggle?.(controller.archives.viewingArchive);
            render();
          });
          tabs.append(tab);
        }
        historyDrawerEl.append(tabs);

        const body = el(doc, 'div', 'history-archive-turns');
        for (const turn of viewing.turns) {
          const item = el(doc, 'article', 'history-archive-turn');
          if (turn.userText) item.append(el(doc, 'p', 'history-archive-user', turn.userText));
          if (turn.answerText) item.append(el(doc, 'p', 'history-archive-answer', turn.answerText));
          body.append(item);
        }
        historyDrawerEl.append(body);
      }
    }
  }

  const onBasisClick = () => controller.setBasisExpanded(!controller.basisExpanded);
  const onKeyDown = (e) => {
    if (e.key === 'Escape') {
      if (controller.basisExpanded) controller.setBasisExpanded(false);
      if (controller.pendingClarify) controller.clearClarify();
    }
  };
  basisToggleEl?.addEventListener('click', onBasisClick);
  focusBarEl.addEventListener('keydown', onKeyDown);

  const unsubscribe = controller.subscribe(render);
  render();

  return {
    render,
    destroy() {
      unsubscribe();
      basisToggleEl?.removeEventListener('click', onBasisClick);
      focusBarEl.removeEventListener('keydown', onKeyDown);
    },
  };
}
