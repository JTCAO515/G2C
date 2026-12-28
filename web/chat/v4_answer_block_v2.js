// Go2China Build 109 WS-3 — Closed `AnswerBlock.v2` Inbound Validator & Natural Expiry Degrader
// Pure ES module (browser & Node.js compatible, zero dependencies).
// Exact parity with `contracts/ui/AnswerBlock-v2.schema.json`, `backend/cj_api/lio_v4/answer_block_v2.py`,
// and `ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4AnswerBlockV2.swift`.

export const ANSWER_BLOCK_V2_SCHEMA_VERSION = 'AnswerBlock.v2';
export const MAX_ANSWER_BLOCK_V2_BYTES = 262_144;
export const MAX_BLOCKS_PER_BATCH = 24;

export const ALL_BLOCK_KINDS = Object.freeze([
  'prose',
  'place_card',
  'place_carousel',
  'trip_draft_card',
  'trip_diff_card',
  'tool_action_strip',
  'inline_widget',
  'verified_link_card',
  'commerce_action_card',
]);
const ALL_BLOCK_KINDS_SET = new Set(ALL_BLOCK_KINDS);

const PROGRESSIVE_ALLOWED_KINDS = new Set([
  'prose',
  'place_card',
  'place_carousel',
  'tool_action_strip',
  'inline_widget',
  'verified_link_card',
]);
const READ_ONLY_PLACE_ACTIONS = new Set(['focus', 'navigate']);
const WRITE_PLACE_ACTIONS = new Set(['propose_stop', 'propose_wish', 'show_driver']);
const ALL_PLACE_ACTIONS = new Set([...READ_ONLY_PLACE_ACTIONS, ...WRITE_PLACE_ACTIONS]);

export const REGISTERED_TOOLS_22 = Object.freeze([
  'show-cards',
  'translation',
  'face-to-face',
  'taxi',
  'metro-guide',
  'transport',
  'hotels',
  'eat-play',
  'convenience',
  'money',
  'nearby',
  'attraction-booking',
  'menu-order',
  'payment-guide',
  'currency',
  'return-hotel',
  'arrival',
  'reminders',
  'roadbook',
  'local-support',
  'scan',
  'picks',
]);
const REGISTERED_TOOLS_SET = new Set(REGISTERED_TOOLS_22);

const ENVELOPE_CANDIDATE_KEYS_SET = new Set([
  'schema',
  'batch_id',
  'view_ref',
  'projection_id',
  'authority_ref',
  'blocks',
  'answer_block_v2',
]);
const BLOCK_HINT_KEYS_SET = new Set([
  'kind',
  'runs',
  'place',
  'places',
  'draft_ref',
  'proposal_ref',
  'entries',
  'widget',
  'snapshot_ref',
  'evidence_ref',
  'target_ref',
  'policy_ref',
  'offer_ref',
  'cancellation_ref',
  'seller',
  'mor',
]);
const CANDIDATE_MAX_DEPTH = 8;

const ROOT_ALLOWED_KEYS = new Set([
  'schema',
  'batch_id',
  'view_ref',
  'revision',
  'risk',
  'release',
  'blocks',
  'projection_id',
  'authority_ref',
]);
const SLOT_ALLOWED_KEYS = new Set(['list_id', 'ordinal', 'item_ref']);
const MEDIA_ALLOWED_KEYS = new Set(['credit_ref', 'label', 'asset_ref']);
const PLACE_ALLOWED_KEYS = new Set(['slot', 'place_ref', 'name', 'area_label', 'media', 'actions']);
const TOOL_ENTRY_ALLOWED_KEYS = new Set(['tool', 'parameters_ref']);
const DAY_ALLOWED_KEYS = new Set(['day', 'segments']);
const SEGMENT_ALLOWED_KEYS = new Set(['leg_ref', 'city_key', 'city_label', 'stops', 'purpose']);
const BLOCK_ALLOWED_KEYS = Object.freeze({
  prose: new Set(['kind', 'block_id', 'runs']),
  place_card: new Set(['kind', 'block_id', 'place']),
  place_carousel: new Set(['kind', 'block_id', 'places']),
  trip_draft_card: new Set([
    'kind',
    'block_id',
    'draft_ref',
    'plan_revision',
    'days',
    'action',
    'day_count',
    'verified_plan_ref',
    'transfer_refs',
  ]),
  trip_diff_card: new Set([
    'kind',
    'block_id',
    'proposal_ref',
    'expires_at',
    'change_count',
    'action',
    'journey_ref',
    'read_set_ref',
    'diff_version',
  ]),
  tool_action_strip: new Set(['kind', 'block_id', 'entries']),
  inline_widget: new Set(['kind', 'block_id', 'widget', 'snapshot_ref', 'observed_at', 'expires_at']),
  verified_link_card: new Set([
    'kind',
    'block_id',
    'evidence_ref',
    'target_ref',
    'scope',
    'label',
    'expires_at',
    'action',
    'policy_ref',
  ]),
  commerce_action_card: new Set([
    'kind',
    'block_id',
    'category',
    'offer_ref',
    'target_ref',
    'partner',
    'seller',
    'mor',
    'cancellation_ref',
    'suitability',
    'expires_at',
    'action',
    'policy_ref',
  ]),
});
const RUN_ALLOWED_KEYS = Object.freeze({
  text: new Set(['type', 'text']),
  entity: new Set(['type', 'label', 'slot']),
  cite: new Set(['type', 'label', 'evidence_ref']),
});

const MEDIA_LABELS = new Set(['illustration', 'licensed_photo']);
const SEGMENT_PURPOSES = new Set(['visit', 'transfer', 'rest', 'arrival', 'departure']);
const WIDGET_KINDS = new Set(['weather', 'fx', 'route', 'reminder']);
const LINK_SCOPES = new Set(['official_only', 'source']);
const COMMERCE_CATEGORIES = new Set(['hotel', 'flight', 'pickup', 'connectivity', 'local_service']);
const SUITABILITY_VALUES = new Set(['verified', 'unknown']);
const EXPIRING_BLOCK_KINDS = new Set([
  'commerce_action_card',
  'inline_widget',
  'verified_link_card',
  'trip_diff_card',
]);

const UUID_LOWER_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const CITY_KEY_CN_RE = /^CN_[0-9]{6}$/;
const RAW_URL_RE = /(?:[a-zA-Z][a-zA-Z0-9+.\-]*:\/\/|[mM][aA][iI][lL][tT][oO]:|[tT][eE][lL]:)/;
const RFC3339_DT_RE =
  /^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$/;

// Shared RFC 4122 UUIDv5 namespaces matching Python & Swift verbatim.
const PLACE_REF_NAMESPACE = '5e3d4c2b-1a0f-4e7d-8c6b-0f1e2d3c4b5a';
const OFFICIAL_VENUE_TARGET_NAMESPACE = '8b6c7d5e-4f3a-4b0c-9d7e-3c4d5e6f7a8b';
const DEGRADED_BLOCK_NAMESPACE = '9c7d8e6f-5a4b-4c1d-8e9f-4d5e6f7a8b9c';

// ---------------------------------------------------------------------------
// Pure JS RFC 4122 UUIDv5 (SHA-1) — browser & Node.js compatible
// ---------------------------------------------------------------------------

function sha1Bytes(input) {
  const len = input.length;
  const bitLenHi = Math.floor((len * 8) / 0x100000000);
  const bitLenLo = (len * 8) >>> 0;
  const paddedLen = ((len + 9 + 63) >>> 6) << 6;
  const buf = new Uint8Array(paddedLen);
  buf.set(input);
  buf[len] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(paddedLen - 8, bitLenHi, false);
  view.setUint32(paddedLen - 4, bitLenLo, false);

  let h0 = 0x67452301;
  let h1 = 0xefcdab89;
  let h2 = 0x98badcfe;
  let h3 = 0x10325476;
  let h4 = 0xc3d2e1f0;
  const w = new Uint32Array(80);

  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i += 1) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 80; i += 1) {
      const n = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16];
      w[i] = ((n << 1) | (n >>> 31)) >>> 0;
    }
    let a = h0;
    let b = h1;
    let c = h2;
    let d = h3;
    let e = h4;
    for (let i = 0; i < 80; i += 1) {
      let f;
      let k;
      if (i < 20) {
        f = (b & c) | (~b & d);
        k = 0x5a827999;
      } else if (i < 40) {
        f = b ^ c ^ d;
        k = 0x6ed9eba1;
      } else if (i < 60) {
        f = (b & c) | (b & d) | (c & d);
        k = 0x8f1bbcdc;
      } else {
        f = b ^ c ^ d;
        k = 0xca62c1d6;
      }
      const temp = ((((a << 5) | (a >>> 27)) >>> 0) + f + e + k + w[i]) >>> 0;
      e = d;
      d = c;
      c = ((b << 30) | (b >>> 2)) >>> 0;
      b = a;
      a = temp;
    }
    h0 = (h0 + a) >>> 0;
    h1 = (h1 + b) >>> 0;
    h2 = (h2 + c) >>> 0;
    h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0;
  }

  const out = new Uint8Array(20);
  const outView = new DataView(out.buffer);
  outView.setUint32(0, h0, false);
  outView.setUint32(4, h1, false);
  outView.setUint32(8, h2, false);
  outView.setUint32(12, h3, false);
  outView.setUint32(16, h4, false);
  return out;
}

function uuidStringToBytes(uuid) {
  const hex = uuid.replace(/-/g, '');
  const bytes = new Uint8Array(16);
  for (let i = 0; i < 16; i += 1) {
    bytes[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return bytes;
}

function uuidv5(namespaceUuid, name) {
  const nsBytes = uuidStringToBytes(namespaceUuid);
  const nameBytes = new TextEncoder().encode(name);
  const combined = new Uint8Array(nsBytes.length + nameBytes.length);
  combined.set(nsBytes, 0);
  combined.set(nameBytes, nsBytes.length);
  const digest = sha1Bytes(combined);
  digest[6] = (digest[6] & 0x0f) | 0x50;
  digest[8] = (digest[8] & 0x3f) | 0x80;
  const hex = Array.from(digest.slice(0, 16), (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20, 32)}`;
}

// ---------------------------------------------------------------------------
// ADR-0018 R11 Official-Exclusive 10 Attractions Guard
// ---------------------------------------------------------------------------

export const OFFICIAL_EXCLUSIVE_VENUE_IDS = Object.freeze([
  'beijing.palace-museum',
  'beijing.national-museum',
  'beijing.tiananmen-square',
  'beijing.tiananmen-rostrum',
  'beijing.mao-mausoleum',
  'beijing.prince-gong-mansion',
  'xian.shaanxi-history-museum',
  'xian.beilin-museum',
  'chengdu.museum',
  'shanghai.museum-east',
]);

const OFFICIAL_PLACE_IDS = Object.freeze([
  'pl_bj_gugong',
  'pl_bj_guobo',
  'pl_bj_tiananmen_guangchang',
  'pl_bj_tiananmen_chenglou',
  'pl_bj_maozhuxi_jiniantang',
  'pl_bj_gongwangfu',
  'pl_xa_shanlibo',
  'pl_xa_beilin',
  'pl_cd_chengdu_bowuguan',
  'pl_sh_shangbo_dongguan',
]);

const OFFICIAL_EXCLUSIVE_TARGET_REFS = new Set([
  ...OFFICIAL_EXCLUSIVE_VENUE_IDS.map((vid) => uuidv5(OFFICIAL_VENUE_TARGET_NAMESPACE, `g2c:official_venue:${vid}`)),
  ...OFFICIAL_PLACE_IDS.map((pid) => uuidv5(PLACE_REF_NAMESPACE, `g2c:place:${pid}`)),
]);

const OFFICIAL_EXCLUSIVE_TOKENS = Object.freeze([
  '故宫博物院',
  '故宫',
  '紫禁城',
  'palace museum',
  'forbidden city',
  '中国国家博物馆',
  '国家博物馆',
  '国博',
  'national museum of china',
  '天安门广场',
  "tian'anmen square",
  'tiananmen square',
  '天安门城楼',
  "tian'anmen rostrum",
  'tiananmen rostrum',
  "tian'anmen gate tower",
  'tiananmen gate tower',
  '毛主席纪念堂',
  'chairman mao memorial hall',
  'mausoleum of mao zedong',
  'mao mausoleum',
  '恭王府',
  "prince gong's mansion",
  'prince gong mansion',
  "prince kung's palace museum",
  '陕西历史博物馆',
  '陕历博',
  'shaanxi history museum',
  '西安碑林博物馆',
  '碑林博物馆',
  'stele forest',
  'beilin museum',
  '成都博物馆',
  'chengdu museum',
  '上海博物馆东馆',
  '上海博物馆',
  'shanghai museum east',
]);

function normalizeOfficialMatchText(text) {
  return String(text || '')
    .normalize('NFKC')
    .replace(/[\u2018\u2019\u02bc\uff07`]/g, "'")
    .replace(/[\u200b-\u200f\u2060\ufeff]/g, '')
    .replace(/[-_./]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
}

export function isOfficialExclusiveTarget({ targetRef = '', seller = '', mor = '' } = {}) {
  if (typeof targetRef === 'string' && OFFICIAL_EXCLUSIVE_TARGET_REFS.has(targetRef)) {
    return true;
  }
  const combined = [seller, mor]
    .filter((s) => typeof s === 'string' && s.trim())
    .map(normalizeOfficialMatchText);
  for (const cand of combined) {
    for (const token of OFFICIAL_EXCLUSIVE_TOKENS) {
      if (cand.includes(normalizeOfficialMatchText(token))) {
        return true;
      }
    }
  }
  return false;
}

// ---------------------------------------------------------------------------
// Error & Candidate Detection
// ---------------------------------------------------------------------------

export class AnswerBlockV2ValidationError extends Error {
  constructor(code, message, path = '$') {
    super(`[${code}] ${path}: ${message}`);
    this.name = 'AnswerBlockV2ValidationError';
    this.code = code;
    this.path = path;
  }
}

function isCandidateNode(node, depth) {
  if (depth > CANDIDATE_MAX_DEPTH || node === null || node === undefined) {
    return false;
  }
  if (typeof node === 'string') {
    return node.trim().toLowerCase() === 'answerblock.v2';
  }
  if (Array.isArray(node)) {
    return node.some((item) => isCandidateNode(item, depth + 1));
  }
  if (typeof node === 'object') {
    const keys = Object.keys(node);
    const normKeys = new Set();
    for (const key of keys) {
      const norm = key.trim().toLowerCase();
      if (ENVELOPE_CANDIDATE_KEYS_SET.has(norm)) return true;
      normKeys.add(norm);
    }
    if (normKeys.has('block_id')) {
      let hasHint = false;
      for (const nk of normKeys) {
        if (BLOCK_HINT_KEYS_SET.has(nk)) {
          hasHint = true;
          break;
        }
      }
      if (depth > 0 || !Object.hasOwn(node, 'block_id') || hasHint) {
        return true;
      }
      const bid = node.block_id;
      if (typeof bid === 'string' && UUID_LOWER_RE.test(bid.trim().toLowerCase())) {
        return true;
      }
    }
    for (const key of keys) {
      const val = node[key];
      if (key.trim().toLowerCase() === 'kind' && typeof val === 'string') {
        if (ALL_BLOCK_KINDS_SET.has(val.trim().toLowerCase())) return true;
      }
      if (isCandidateNode(val, depth + 1)) return true;
    }
  }
  return false;
}

export function isAnswerBlockV2Candidate(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return false;
  }
  return isCandidateNode(payload, 0);
}

// ---------------------------------------------------------------------------
// Primitive Validators
// ---------------------------------------------------------------------------

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function requireExactKeys(obj, allowed, required, path) {
  const keys = Object.keys(obj);
  for (const k of keys) {
    if (!allowed.has(k)) {
      throw new AnswerBlockV2ValidationError('additional_property', `unexpected property ${JSON.stringify(k)}`, path);
    }
  }
  for (const req of required) {
    if (!Object.hasOwn(obj, req)) {
      throw new AnswerBlockV2ValidationError('schema_violation', `missing required property ${JSON.stringify(req)}`, path);
    }
  }
}

function requireStrictInt(value, lo, hi, path) {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < lo || value > hi) {
    throw new AnswerBlockV2ValidationError('invalid_type', `expected integer in [${lo}, ${hi}]`, path);
  }
  return value;
}

function requireUUID(value, path) {
  if (typeof value !== 'string' || !UUID_LOWER_RE.test(value)) {
    throw new AnswerBlockV2ValidationError('invalid_uuid', `expected canonical lowercase UUID`, path);
  }
  return value;
}

function requireSafeString(value, maxLen, path) {
  if (typeof value !== 'string') {
    throw new AnswerBlockV2ValidationError('schema_violation', 'expected string', path);
  }
  const codePoints = Array.from(value);
  if (codePoints.length < 1 || codePoints.length > maxLen) {
    throw new AnswerBlockV2ValidationError('schema_violation', `string length out of 1..${maxLen}`, path);
  }
  if (RAW_URL_RE.test(value)) {
    throw new AnswerBlockV2ValidationError('raw_url', 'raw URL or mailto:/tel: scheme is forbidden', path);
  }
  for (const ch of codePoints) {
    const cp = ch.codePointAt(0);
    if (
      cp <= 0x1f ||
      cp === 0x7f ||
      (cp >= 0x202a && cp <= 0x202e) ||
      (cp >= 0x2066 && cp <= 0x2069) ||
      cp === 0x3c ||
      cp === 0x3e
    ) {
      throw new AnswerBlockV2ValidationError(
        'invalid_control_or_bidi',
        'control characters, BiDi overrides/isolates, or HTML angle brackets are forbidden',
        path,
      );
    }
  }
  return value;
}

function parseRFC3339Ms(value, path) {
  if (typeof value !== 'string' || value.length > 36 || !RFC3339_DT_RE.test(value)) {
    throw new AnswerBlockV2ValidationError('invalid_time_window', 'malformed RFC3339 timestamp', path);
  }
  const normalized = value.replace('t', 'T').replace('z', 'Z');
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|([+-])(\d{2}):(\d{2}))$/.exec(
    normalized,
  );
  if (!m) {
    throw new AnswerBlockV2ValidationError('invalid_time_window', 'unparseable RFC3339 timestamp', path);
  }
  const [, yr, mo, dy, hr, mn, sc, frac, tz, tzSign, tzH, tzM] = m;
  const year = Number(yr);
  const month = Number(mo);
  const day = Number(dy);
  const hour = Number(hr);
  const minute = Number(mn);
  const second = Number(sc);
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59) {
    throw new AnswerBlockV2ValidationError('invalid_time_window', 'invalid calendar field in RFC3339 timestamp', path);
  }
  const probe = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
  if (
    probe.getUTCFullYear() !== year ||
    probe.getUTCMonth() !== month - 1 ||
    probe.getUTCDate() !== day
  ) {
    throw new AnswerBlockV2ValidationError('invalid_time_window', 'non-existent calendar date in RFC3339 timestamp', path);
  }
  let offsetMs = 0;
  if (tz !== 'Z') {
    const oh = Number(tzH);
    const om = Number(tzM);
    if (oh > 23 || om > 59) {
      throw new AnswerBlockV2ValidationError('invalid_time_window', 'invalid timezone offset', path);
    }
    offsetMs = (oh * 60 + om) * 60 * 1000 * (tzSign === '+' ? 1 : -1);
  }
  const msFrac = frac ? Number(frac.slice(0, 3).padEnd(3, '0')) : 0;
  return probe.getTime() + msFrac - offsetMs;
}

function normalizeNowMs(now) {
  if (now === undefined || now === null) return Date.now();
  if (now instanceof Date) return now.getTime();
  if (typeof now === 'number' && Number.isFinite(now)) return now;
  if (typeof now === 'string') return parseRFC3339Ms(now, '$now');
  throw new AnswerBlockV2ValidationError('invalid_time_window', 'invalid evaluation now value');
}

function canonicalForSet(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonicalForSet).join(',')}]`;
  const keys = Object.keys(value).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalForSet(value[k])}`).join(',')}}`;
}

// ---------------------------------------------------------------------------
// Core Validator
// ---------------------------------------------------------------------------

function validateInternal(batch, { nowMs, authorizedToolsSet, allowNaturalExpiry }) {
  if (!isPlainObject(batch)) {
    throw new AnswerBlockV2ValidationError('schema_violation', 'batch must be a JSON object', '$');
  }
  let serializedBytes;
  try {
    serializedBytes = new TextEncoder().encode(JSON.stringify(batch)).length;
  } catch (err) {
    throw new AnswerBlockV2ValidationError('schema_violation', `non-serializable batch: ${err?.message || err}`, '$');
  }
  if (serializedBytes > MAX_ANSWER_BLOCK_V2_BYTES) {
    throw new AnswerBlockV2ValidationError(
      'payload_too_large',
      `AnswerBlock.v2 payload exceeds ${MAX_ANSWER_BLOCK_V2_BYTES} UTF-8 bytes (${serializedBytes})`,
      '$',
    );
  }

  if (batch.schema !== ANSWER_BLOCK_V2_SCHEMA_VERSION) {
    throw new AnswerBlockV2ValidationError('schema_violation', `schema must be ${ANSWER_BLOCK_V2_SCHEMA_VERSION}`, '$.schema');
  }
  requireUUID(batch.batch_id, '$.batch_id');
  requireUUID(batch.view_ref, '$.view_ref');
  requireStrictInt(batch.revision, 1, 2_147_483_647, '$.revision');
  requireUUID(batch.projection_id, '$.projection_id');
  requireUUID(batch.authority_ref, '$.authority_ref');

  const release = batch.release;
  const risk = batch.risk;
  if (release !== 'progressive' && release !== 'verified_batch') {
    throw new AnswerBlockV2ValidationError('schema_violation', `invalid release ${String(release)}`, '$.release');
  }
  if (risk !== 'R0' && risk !== 'R1' && risk !== 'R2' && risk !== 'R3') {
    throw new AnswerBlockV2ValidationError('schema_violation', `invalid risk ${String(risk)}`, '$.risk');
  }
  if (release === 'progressive' && risk !== 'R0' && risk !== 'R1') {
    throw new AnswerBlockV2ValidationError('progressive_write_action', 'progressive permits only R0/R1 risk', '$.risk');
  }
  if (release === 'verified_batch' && risk !== 'R2' && risk !== 'R3') {
    throw new AnswerBlockV2ValidationError('schema_violation', 'verified_batch requires R2/R3 risk', '$.risk');
  }

  const blocks = batch.blocks;
  if (!Array.isArray(blocks) || blocks.length < 1 || blocks.length > MAX_BLOCKS_PER_BATCH) {
    throw new AnswerBlockV2ValidationError('schema_violation', `blocks must have 1..${MAX_BLOCKS_PER_BATCH} items`, '$.blocks');
  }

  const seenBlockIds = new Set();
  const seenBlockCanonical = new Set();
  const batchSlotBindings = new Map();

  function validateSlot(slotObj, path) {
    if (!isPlainObject(slotObj)) {
      throw new AnswerBlockV2ValidationError('schema_violation', 'slot must be an object', path);
    }
    const listId = requireUUID(slotObj.list_id, `${path}.list_id`);
    const ordinal = requireStrictInt(slotObj.ordinal, 1, 128, `${path}.ordinal`);
    const itemRef = requireUUID(slotObj.item_ref, `${path}.item_ref`);
    requireExactKeys(slotObj, SLOT_ALLOWED_KEYS, SLOT_ALLOWED_KEYS, path);
    const key = `${listId}:${ordinal}`;
    const prev = batchSlotBindings.get(key);
    if (prev !== undefined && prev !== itemRef) {
      throw new AnswerBlockV2ValidationError('duplicate_slot', `slot (${listId}, ${ordinal}) bound to conflicting item_ref`, path);
    }
    batchSlotBindings.set(key, itemRef);
    return { listId, ordinal, itemRef };
  }

  function validatePlace(placeObj, path) {
    if (!isPlainObject(placeObj)) {
      throw new AnswerBlockV2ValidationError('schema_violation', 'place must be an object', path);
    }
    const slot = validateSlot(placeObj.slot, `${path}.slot`);
    const placeRef = requireUUID(placeObj.place_ref, `${path}.place_ref`);
    requireSafeString(placeObj.name, 96, `${path}.name`);
    requireSafeString(placeObj.area_label, 96, `${path}.area_label`);
    if (!Array.isArray(placeObj.media) || placeObj.media.length > 3) {
      throw new AnswerBlockV2ValidationError('schema_violation', 'media must have 0..3 items', `${path}.media`);
    }
    const seenMedia = new Set();
    for (let mIdx = 0; mIdx < placeObj.media.length; mIdx += 1) {
      const m = placeObj.media[mIdx];
      const mPath = `${path}.media[${mIdx}]`;
      if (!isPlainObject(m)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'media item must be object', mPath);
      }
      requireUUID(m.credit_ref, `${mPath}.credit_ref`);
      requireUUID(m.asset_ref, `${mPath}.asset_ref`);
      if (!MEDIA_LABELS.has(m.label)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'invalid media label', `${mPath}.label`);
      }
      requireExactKeys(m, MEDIA_ALLOWED_KEYS, MEDIA_ALLOWED_KEYS, mPath);
      const mk = canonicalForSet(m);
      if (seenMedia.has(mk)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'duplicate media item', mPath);
      }
      seenMedia.add(mk);
    }
    if (!Array.isArray(placeObj.actions) || placeObj.actions.length > 4) {
      throw new AnswerBlockV2ValidationError('schema_violation', 'actions must have 0..4 items', `${path}.actions`);
    }
    const seenActions = new Set();
    for (let aIdx = 0; aIdx < placeObj.actions.length; aIdx += 1) {
      const act = placeObj.actions[aIdx];
      const aPath = `${path}.actions[${aIdx}]`;
      if (typeof act !== 'string' || !ALL_PLACE_ACTIONS.has(act)) {
        throw new AnswerBlockV2ValidationError('schema_violation', `invalid place action ${String(act)}`, aPath);
      }
      if (release === 'progressive' && WRITE_PLACE_ACTIONS.has(act)) {
        throw new AnswerBlockV2ValidationError('progressive_write_action', `progressive forbids write action ${act}`, aPath);
      }
      if (seenActions.has(act)) {
        throw new AnswerBlockV2ValidationError('schema_violation', `duplicate place action ${act}`, aPath);
      }
      seenActions.add(act);
    }
    requireExactKeys(placeObj, PLACE_ALLOWED_KEYS, PLACE_ALLOWED_KEYS, path);
    return { ...slot, placeRef };
  }

  for (let idx = 0; idx < blocks.length; idx += 1) {
    const blk = blocks[idx];
    const bPath = `$.blocks[${idx}]`;
    if (!isPlainObject(blk)) {
      throw new AnswerBlockV2ValidationError('schema_violation', 'block must be an object', bPath);
    }
    const kind = blk.kind;
    if (typeof kind !== 'string' || !ALL_BLOCK_KINDS_SET.has(kind)) {
      throw new AnswerBlockV2ValidationError('schema_violation', `unknown block kind ${String(kind)}`, `${bPath}.kind`);
    }
    const blockId = requireUUID(blk.block_id, `${bPath}.block_id`);
    if (seenBlockIds.has(blockId)) {
      throw new AnswerBlockV2ValidationError('duplicate_block_id', `duplicate block_id ${blockId}`, `${bPath}.block_id`);
    }
    seenBlockIds.add(blockId);

    if (release === 'progressive' && !PROGRESSIVE_ALLOWED_KINDS.has(kind)) {
      throw new AnswerBlockV2ValidationError('progressive_write_action', `progressive forbids block kind ${kind}`, `${bPath}.kind`);
    }

    if (kind === 'prose') {
      if (!Array.isArray(blk.runs) || blk.runs.length < 1 || blk.runs.length > 48) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'runs must have 1..48 items', `${bPath}.runs`);
      }
      for (let rIdx = 0; rIdx < blk.runs.length; rIdx += 1) {
        const run = blk.runs[rIdx];
        const rPath = `${bPath}.runs[${rIdx}]`;
        if (!isPlainObject(run) || typeof run.type !== 'string' || !Object.hasOwn(RUN_ALLOWED_KEYS, run.type)) {
          throw new AnswerBlockV2ValidationError('schema_violation', 'invalid prose run', rPath);
        }
        if (run.type === 'text') {
          requireSafeString(run.text, 768, `${rPath}.text`);
        } else if (run.type === 'entity') {
          requireSafeString(run.label, 96, `${rPath}.label`);
          validateSlot(run.slot, `${rPath}.slot`);
        } else if (run.type === 'cite') {
          requireSafeString(run.label, 96, `${rPath}.label`);
          requireUUID(run.evidence_ref, `${rPath}.evidence_ref`);
        }
        requireExactKeys(run, RUN_ALLOWED_KEYS[run.type], RUN_ALLOWED_KEYS[run.type], rPath);
      }
    } else if (kind === 'place_card') {
      validatePlace(blk.place, `${bPath}.place`);
    } else if (kind === 'place_carousel') {
      if (!Array.isArray(blk.places) || blk.places.length < 2 || blk.places.length > 6) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'places must have 2..6 items', `${bPath}.places`);
      }
      const listIds = new Set();
      const slotKeys = new Set();
      const itemRefs = new Set();
      const placeRefs = new Set();
      const ordinals = [];
      for (let pIdx = 0; pIdx < blk.places.length; pIdx += 1) {
        const info = validatePlace(blk.places[pIdx], `${bPath}.places[${pIdx}]`);
        const sk = `${info.listId}:${info.ordinal}`;
        if (slotKeys.has(sk)) {
          throw new AnswerBlockV2ValidationError('duplicate_slot', 'duplicate slot in place_carousel', `${bPath}.places[${pIdx}].slot`);
        }
        if (itemRefs.has(info.itemRef) || placeRefs.has(info.placeRef)) {
          throw new AnswerBlockV2ValidationError('duplicate_slot', 'duplicate place_ref or item_ref in place_carousel', `${bPath}.places[${pIdx}]`);
        }
        slotKeys.add(sk);
        itemRefs.add(info.itemRef);
        placeRefs.add(info.placeRef);
        listIds.add(info.listId);
        ordinals.push(info.ordinal);
      }
      if (listIds.size > 1) {
        throw new AnswerBlockV2ValidationError('mixed_list_id', 'place_carousel must share one list_id', `${bPath}.places`);
      }
      for (let i = 1; i < ordinals.length; i += 1) {
        if (ordinals[i] <= ordinals[i - 1]) {
          throw new AnswerBlockV2ValidationError('slot_order_invalid', 'place_carousel ordinals must be strictly ascending', `${bPath}.places`);
        }
      }
    } else if (kind === 'trip_draft_card') {
      requireUUID(blk.draft_ref, `${bPath}.draft_ref`);
      requireStrictInt(blk.plan_revision, 1, 2_147_483_647, `${bPath}.plan_revision`);
      const dayCount = requireStrictInt(blk.day_count, 1, 60, `${bPath}.day_count`);
      requireUUID(blk.verified_plan_ref, `${bPath}.verified_plan_ref`);
      if (blk.action !== 'review_draft') {
        throw new AnswerBlockV2ValidationError('schema_violation', 'action must be review_draft', `${bPath}.action`);
      }
      if (!Array.isArray(blk.transfer_refs) || blk.transfer_refs.length > 32) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'invalid transfer_refs', `${bPath}.transfer_refs`);
      }
      const seenTransfers = new Set();
      for (let tIdx = 0; tIdx < blk.transfer_refs.length; tIdx += 1) {
        const ref = requireUUID(blk.transfer_refs[tIdx], `${bPath}.transfer_refs[${tIdx}]`);
        if (seenTransfers.has(ref)) {
          throw new AnswerBlockV2ValidationError('schema_violation', 'duplicate transfer_ref', `${bPath}.transfer_refs[${tIdx}]`);
        }
        seenTransfers.add(ref);
      }
      if (!Array.isArray(blk.days) || blk.days.length < 1 || blk.days.length > 60) {
        throw new AnswerBlockV2ValidationError('invalid_day_sequence', 'days must have 1..60 items', `${bPath}.days`);
      }
      const dayNums = [];
      for (let dIdx = 0; dIdx < blk.days.length; dIdx += 1) {
        const dObj = blk.days[dIdx];
        const dPath = `${bPath}.days[${dIdx}]`;
        if (!isPlainObject(dObj)) {
          throw new AnswerBlockV2ValidationError('invalid_day_sequence', 'day must be object', dPath);
        }
        dayNums.push(requireStrictInt(dObj.day, 1, 366, `${dPath}.day`));
        if (!Array.isArray(dObj.segments) || dObj.segments.length < 1 || dObj.segments.length > 16) {
          throw new AnswerBlockV2ValidationError('schema_violation', 'segments must have 1..16 items', `${dPath}.segments`);
        }
        const seenSegs = new Set();
        for (let sIdx = 0; sIdx < dObj.segments.length; sIdx += 1) {
          const seg = dObj.segments[sIdx];
          const sPath = `${dPath}.segments[${sIdx}]`;
          if (!isPlainObject(seg)) {
            throw new AnswerBlockV2ValidationError('schema_violation', 'segment must be object', sPath);
          }
          requireUUID(seg.leg_ref, `${sPath}.leg_ref`);
          if (typeof seg.city_key !== 'string' || !CITY_KEY_CN_RE.test(seg.city_key)) {
            throw new AnswerBlockV2ValidationError('schema_violation', 'invalid city_key', `${sPath}.city_key`);
          }
          requireSafeString(seg.city_label, 96, `${sPath}.city_label`);
          if (!SEGMENT_PURPOSES.has(seg.purpose)) {
            throw new AnswerBlockV2ValidationError('schema_violation', 'invalid purpose', `${sPath}.purpose`);
          }
          if (!Array.isArray(seg.stops) || seg.stops.length > 60) {
            throw new AnswerBlockV2ValidationError('schema_violation', 'invalid stops', `${sPath}.stops`);
          }
          const segSlots = new Set();
          for (let stIdx = 0; stIdx < seg.stops.length; stIdx += 1) {
            const st = validateSlot(seg.stops[stIdx], `${sPath}.stops[${stIdx}]`);
            const sk = `${st.listId}:${st.ordinal}`;
            if (segSlots.has(sk)) {
              throw new AnswerBlockV2ValidationError('duplicate_slot', 'duplicate stop slot in segment', `${sPath}.stops[${stIdx}]`);
            }
            segSlots.add(sk);
          }
          requireExactKeys(seg, SEGMENT_ALLOWED_KEYS, SEGMENT_ALLOWED_KEYS, sPath);
          const segKey = canonicalForSet(seg);
          if (seenSegs.has(segKey)) {
            throw new AnswerBlockV2ValidationError('schema_violation', 'duplicate segment', sPath);
          }
          seenSegs.add(segKey);
        }
        requireExactKeys(dObj, DAY_ALLOWED_KEYS, DAY_ALLOWED_KEYS, dPath);
      }
      if (dayNums.length !== dayCount || dayNums.some((n, i) => n !== i + 1)) {
        throw new AnswerBlockV2ValidationError('invalid_day_sequence', `days must be contiguous 1..${dayCount}`, `${bPath}.days`);
      }
    } else if (kind === 'trip_diff_card') {
      requireUUID(blk.proposal_ref, `${bPath}.proposal_ref`);
      requireUUID(blk.journey_ref, `${bPath}.journey_ref`);
      requireUUID(blk.read_set_ref, `${bPath}.read_set_ref`);
      requireStrictInt(blk.change_count, 1, 128, `${bPath}.change_count`);
      if (blk.action !== 'review_diff') {
        throw new AnswerBlockV2ValidationError('schema_violation', 'action must be review_diff', `${bPath}.action`);
      }
      if (blk.diff_version !== 'journey-diff.2') {
        throw new AnswerBlockV2ValidationError('schema_violation', 'diff_version must be journey-diff.2', `${bPath}.diff_version`);
      }
      const expMs = parseRFC3339Ms(blk.expires_at, `${bPath}.expires_at`);
      if (!allowNaturalExpiry && expMs <= nowMs) {
        throw new AnswerBlockV2ValidationError('expired_block', 'trip_diff_card is expired', `${bPath}.expires_at`);
      }
    } else if (kind === 'tool_action_strip') {
      if (!Array.isArray(blk.entries) || blk.entries.length < 1 || blk.entries.length > 3) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'entries must have 1..3 items', `${bPath}.entries`);
      }
      const seenEntries = new Set();
      for (let eIdx = 0; eIdx < blk.entries.length; eIdx += 1) {
        const entry = blk.entries[eIdx];
        const ePath = `${bPath}.entries[${eIdx}]`;
        if (!isPlainObject(entry)) {
          throw new AnswerBlockV2ValidationError('schema_violation', 'entry must be object', ePath);
        }
        if (typeof entry.tool !== 'string' || !REGISTERED_TOOLS_SET.has(entry.tool)) {
          throw new AnswerBlockV2ValidationError('unregistered_tool', `unregistered tool ${String(entry.tool)}`, `${ePath}.tool`);
        }
        if (authorizedToolsSet && !authorizedToolsSet.has(entry.tool)) {
          throw new AnswerBlockV2ValidationError('tool_unauthorized', `unauthorized tool ${entry.tool}`, `${ePath}.tool`);
        }
        if (entry.parameters_ref !== null) {
          requireUUID(entry.parameters_ref, `${ePath}.parameters_ref`);
        }
        requireExactKeys(entry, TOOL_ENTRY_ALLOWED_KEYS, TOOL_ENTRY_ALLOWED_KEYS, ePath);
        const ek = canonicalForSet(entry);
        if (seenEntries.has(ek)) {
          throw new AnswerBlockV2ValidationError('schema_violation', 'duplicate tool entry', ePath);
        }
        seenEntries.add(ek);
      }
    } else if (kind === 'inline_widget') {
      if (!WIDGET_KINDS.has(blk.widget)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'invalid widget kind', `${bPath}.widget`);
      }
      requireUUID(blk.snapshot_ref, `${bPath}.snapshot_ref`);
      const obsMs = parseRFC3339Ms(blk.observed_at, `${bPath}.observed_at`);
      const expMs = parseRFC3339Ms(blk.expires_at, `${bPath}.expires_at`);
      if (allowNaturalExpiry) {
        if (expMs <= obsMs) {
          throw new AnswerBlockV2ValidationError('invalid_time_window', 'expires_at must be strictly after observed_at', `${bPath}.expires_at`);
        }
      } else {
        if (expMs <= nowMs) {
          throw new AnswerBlockV2ValidationError('expired_widget', 'inline_widget is expired', `${bPath}.expires_at`);
        }
        if (expMs <= obsMs) {
          throw new AnswerBlockV2ValidationError('invalid_time_window', 'expires_at must be strictly after observed_at', `${bPath}.expires_at`);
        }
      }
    } else if (kind === 'verified_link_card') {
      requireUUID(blk.evidence_ref, `${bPath}.evidence_ref`);
      requireUUID(blk.target_ref, `${bPath}.target_ref`);
      requireUUID(blk.policy_ref, `${bPath}.policy_ref`);
      if (!LINK_SCOPES.has(blk.scope)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'invalid scope', `${bPath}.scope`);
      }
      requireSafeString(blk.label, 96, `${bPath}.label`);
      if (blk.action !== 'review_source') {
        throw new AnswerBlockV2ValidationError('schema_violation', 'action must be review_source', `${bPath}.action`);
      }
      const expMs = parseRFC3339Ms(blk.expires_at, `${bPath}.expires_at`);
      if (!allowNaturalExpiry && expMs <= nowMs) {
        throw new AnswerBlockV2ValidationError('expired_block', 'verified_link_card is expired', `${bPath}.expires_at`);
      }
    } else if (kind === 'commerce_action_card') {
      if (!COMMERCE_CATEGORIES.has(blk.category)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'invalid commerce category', `${bPath}.category`);
      }
      requireUUID(blk.offer_ref, `${bPath}.offer_ref`);
      const targetRef = requireUUID(blk.target_ref, `${bPath}.target_ref`);
      requireUUID(blk.cancellation_ref, `${bPath}.cancellation_ref`);
      requireUUID(blk.policy_ref, `${bPath}.policy_ref`);
      if (blk.partner !== true) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'partner must be true', `${bPath}.partner`);
      }
      const seller = requireSafeString(blk.seller, 96, `${bPath}.seller`);
      const mor = requireSafeString(blk.mor, 96, `${bPath}.mor`);
      if (!SUITABILITY_VALUES.has(blk.suitability)) {
        throw new AnswerBlockV2ValidationError('schema_violation', 'invalid suitability', `${bPath}.suitability`);
      }
      if (blk.action !== 'review_partner') {
        throw new AnswerBlockV2ValidationError('schema_violation', 'action must be review_partner', `${bPath}.action`);
      }
      const expMs = parseRFC3339Ms(blk.expires_at, `${bPath}.expires_at`);
      if (isOfficialExclusiveTarget({ targetRef, seller, mor })) {
        throw new AnswerBlockV2ValidationError(
          'official_exclusive_commerce_forbidden',
          'official-exclusive venue forbids commerce_action_card',
          bPath,
        );
      }
      if (!allowNaturalExpiry && expMs <= nowMs) {
        throw new AnswerBlockV2ValidationError('expired_commerce_offer', 'commerce_action_card is expired', `${bPath}.expires_at`);
      }
    }

    requireExactKeys(blk, BLOCK_ALLOWED_KEYS[kind], BLOCK_ALLOWED_KEYS[kind], bPath);
    const bk = canonicalForSet(blk);
    if (seenBlockCanonical.has(bk)) {
      throw new AnswerBlockV2ValidationError('duplicate_block_id', 'duplicate block item', bPath);
    }
    seenBlockCanonical.add(bk);
  }

  requireExactKeys(batch, ROOT_ALLOWED_KEYS, ROOT_ALLOWED_KEYS, '$');
  return JSON.parse(JSON.stringify(batch));
}

export function validateAnswerBlockV2Batch(batch, { now = null, authorizedTools = null } = {}) {
  const nowMs = normalizeNowMs(now);
  const authorizedToolsSet = authorizedTools ? new Set(authorizedTools) : null;
  return validateInternal(batch, { nowMs, authorizedToolsSet, allowNaturalExpiry: false });
}

function expiryNoticeText(kind, locale, block) {
  const isZh = String(locale || '').toLowerCase().startsWith('zh');
  if (kind === 'commerce_action_card') {
    return isZh
      ? '该合作报价已过期，暂不展示旧价格，请重新获取最新报价。'
      : 'This partner quote has expired. Outdated prices are hidden; request a fresh quote.';
  }
  if (kind === 'verified_link_card') {
    const label = String(block?.label || '').trim();
    // Never join label with ASCII ':' (e.g. "Beijing Hotel:" creates "tel:" and triggers RAW_URL_RE!).
    const prefix = label ? (isZh ? `${label}：` : `${label} — `) : '';
    if (block?.scope === 'official_only') {
      return isZh
        ? `${prefix}该官方渠道核验快照已过期，请直接通过官方渠道核对最新预约与开放信息（本景点仅支持官方渠道，不提供第三方代理链接）。`
        : `${prefix}This verified official-channel snapshot has expired. Please check the official channel directly for current booking and opening details (official channel only; no third-party resale links).`;
    }
    return isZh
      ? `${prefix}该核验来源链接已过期，请重新查询以获取最新官方来源信息。`
      : `${prefix}This verified source link has expired. Refresh or ask again to view the latest verified source.`;
  }
  if (kind === 'trip_diff_card') {
    const count = Number.isSafeInteger(block?.change_count) && block.change_count >= 1 ? block.change_count : null;
    if (isZh) {
      const detail = count !== null ? `（${count} 项变更）` : '';
      return `该行程调整方案${detail}已过期，原行程保持不变，请重新发起确认以生成最新方案。`;
    }
    if (count !== null) {
      const noun = count === 1 ? 'change' : 'changes';
      return `This trip change proposal (${count} ${noun}) has expired. Your itinerary remains unchanged; ask again to generate a fresh proposal.`;
    }
    return 'This trip change proposal has expired. Your itinerary remains unchanged; ask again to generate a fresh proposal.';
  }
  return isZh
    ? '该实时卡片数据已过期，请刷新获取最新信息。'
    : 'This live card has expired. Refresh to view current information.';
}

export function degradeExpiredAnswerBlocks(batch, { now = null, locale = 'zh', authorizedTools = null } = {}) {
  const nowMs = normalizeNowMs(now);
  const authorizedToolsSet = authorizedTools ? new Set(authorizedTools) : null;

  // Step 1: Full closed validation on ORIGINAL batch (permitting ONLY natural `expires_at <= now`).
  const validatedOriginal = validateInternal(batch, {
    nowMs,
    authorizedToolsSet,
    allowNaturalExpiry: true,
  });

  // Step 2: Degrade naturally expired commerce_action_card / inline_widget / verified_link_card / trip_diff_card.
  const existingIds = new Set(validatedOriginal.blocks.map((b) => b.block_id));
  const degradedIds = [];
  const nextBlocks = [];
  for (let idx = 0; idx < validatedOriginal.blocks.length; idx += 1) {
    const blk = validatedOriginal.blocks[idx];
    if (EXPIRING_BLOCK_KINDS.has(blk.kind)) {
      const expMs = parseRFC3339Ms(blk.expires_at, `$.blocks[${idx}].expires_at`);
      if (expMs <= nowMs) {
        degradedIds.push(blk.block_id);
        let replacementId = uuidv5(DEGRADED_BLOCK_NAMESPACE, `expired:${blk.block_id}:${idx}`);
        while (existingIds.has(replacementId)) {
          replacementId = uuidv5(DEGRADED_BLOCK_NAMESPACE, `expired:${replacementId}`);
        }
        existingIds.add(replacementId);
        nextBlocks.push({
          kind: 'prose',
          block_id: replacementId,
          runs: [{ type: 'text', text: expiryNoticeText(blk.kind, locale, blk) }],
        });
        continue;
      }
    }
    nextBlocks.push(blk);
  }

  if (degradedIds.length === 0) {
    return { batch: validatedOriginal, degradedIds: Object.freeze([]) };
  }

  validatedOriginal.blocks = nextBlocks;
  const validatedFinal = validateInternal(validatedOriginal, {
    nowMs,
    authorizedToolsSet,
    allowNaturalExpiry: false,
  });
  return { batch: validatedFinal, degradedIds: Object.freeze(degradedIds) };
}
