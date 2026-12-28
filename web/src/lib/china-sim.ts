// Pure client-side state machine, zero-PII passport stamp sanitizer, and ISO/IEC 18004 QR builder
// for Go2China #B05 China Sim (5-Minute China Survival Sandbox).
// Zero backend LLM calls, zero network dependencies, zero PII, zero innerHTML.

import { encodeQrCodeIso18004 } from '../../chat/qr-iso18004.js';
import type { ToolLocale } from '../data/guides-types';

export type SimMode = 'full5' | 'quick4';

export type SimLevelId =
  | 'pay_scan'
  | 'hsr_gate'
  | 'menu_decode'
  | 'ride_code'
  | 'airport_nia';

export type SimRankTier = 'S' | 'A' | 'B';

export type PlatformColorId = 'blue' | 'yellow' | 'green' | 'purple' | 'orange';

export const LEVEL_ORDER_FULL5: readonly SimLevelId[] = Object.freeze([
  'pay_scan',
  'hsr_gate',
  'menu_decode',
  'ride_code',
  'airport_nia',
]);

export const LEVEL_ORDER_QUICK4: readonly SimLevelId[] = Object.freeze([
  'pay_scan',
  'hsr_gate',
  'menu_decode',
  'ride_code',
]);

export const LEVEL_TIME_LIMIT_SEC: Readonly<Record<SimLevelId, number>> = Object.freeze({
  pay_scan: 60,
  hsr_gate: 60,
  menu_decode: 60,
  ride_code: 45,
  airport_nia: 45,
});

export const CHINA_SIM_DISCLAIMER_EN =
  'Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306.';

// Pure Simplified Chinese BrightFace red line: zero Latin, Kana, Hangul, or Cyrillic characters.
export const BRIGHT_FACE_ALLERGY_ZH =
  '我有严重食物过敏，不能吃花生、花生油和猪油。请确认完全不含这些食材，谢谢！';

export const LEVEL1_BREAKFAST_RMB = 28;
export const LEVEL1_SECOND_ORDER_RMB = 240;
export const LEVEL1_FEE_THRESHOLD_RMB = 200;
export const LEVEL1_FOREIGN_CARD_FEE_RATE = 0.03;
export const LEVEL1_FEE_SAVED_RMB = Number(
  (LEVEL1_SECOND_ORDER_RMB * LEVEL1_FOREIGN_CARD_FEE_RATE).toFixed(2),
);

export const LEVEL1_VOICE_CONFIRM_ZH = '收款二十八元，支付成功！';
export const LEVEL2_TICKET_CAR = '04';
export const LEVEL2_CORRECT_PLATFORM_COLOR: PlatformColorId = 'green';
export const LEVEL2_PLATFORM_COLORS: readonly PlatformColorId[] = Object.freeze([
  'blue',
  'yellow',
  'green',
  'purple',
  'orange',
]);

export const LEVEL3_TEA_FEE_RMB = 8;
export const LEVEL4_VOICE_PROMPT_ZH = '您好，请问手机尾号是多少？';
export const LEVEL4_VIRTUAL_TAIL4 = '7392';
export const LEVEL4_VIRTUAL_PLATE = '沪A·D8829';

export type SimAction =
  // Level 1: Breakfast scan + ¥240 split Easter egg
  | { type: 'pay_confirm_28' }
  | { type: 'pay_try_cash' }
  | { type: 'pay_split_240' }
  | { type: 'pay_single_240' }
  // Level 2: 12306 HSR passport gate + 5-color car marker
  | { type: 'hsr_choose_lane'; lane: 'mainland_id' | 'manual_passport' }
  | { type: 'hsr_choose_color'; color: PlatformColorId }
  // Level 3: Table QR menu decode + ¥8 tea/tissue removal + BrightFace allergy card
  | { type: 'menu_toggle_lens' }
  | { type: 'menu_toggle_tea_fee' }
  | { type: 'menu_choose_dish'; dish: 'peanut_noodles' | 'lard_rice' | 'steamed_veg_tofu' }
  | { type: 'menu_show_brightface' }
  // Level 4: Ride-hailing tail-4 code + virtual plate confirmation
  | { type: 'ride_choose_tail4'; code: string }
  | { type: 'ride_choose_plate'; plate: string }
  // Level 5: Airport instant tax refund + fake NIA phishing trap
  | { type: 'nia_choose_portal'; portal: 'official_free' | 'fake_paid_49' | 'terminal_tout' }
  | { type: 'tax_choose_step'; step: 'customs_verify_before_bagdrop' | 'skip_customs_board' | 'pack_sealed_checked' };

export interface SimLevelRecord {
  levelId: SimLevelId;
  completed: boolean;
  mistakes: number;
  elapsedSec: number;
  easterEggTriggered: boolean;
}

export interface SimSessionState {
  mode: SimMode;
  levels: readonly SimLevelId[];
  currentIndex: number;
  subStep: 0 | 1;
  levelElapsedSec: number;
  totalElapsedSec: number;
  mistakes: number;
  score: number;
  splitFeeSavedRmb: number;
  menuLensActive: boolean;
  menuTeaFeeRemoved: boolean;
  menuBrightFaceShown: boolean;
  lastFeedbackKind: 'idle' | 'success' | 'easter_egg' | 'mistake' | 'info';
  lastFeedbackCode: string;
  voiceBannerZh: string | null;
  completed: boolean;
  records: Record<SimLevelId, SimLevelRecord>;
}

export interface StampSanitizeResult {
  nickname: string;
  departureCity: string;
  piiBlocked: boolean;
  blockedReasons: string[];
}

export interface SimStampSummary {
  mode: SimMode;
  locale: ToolLocale;
  rank: SimRankTier;
  percentileTopPct: number;
  clearedLevels: number;
  totalLevels: number;
  totalElapsedSec: number;
  mistakes: number;
  score: number;
  feeSavedRmb: number;
  weakestLevel: SimLevelId | null;
  nickname: string;
  departureCity: string;
  anonymousRef: string;
  universalLinkUrl: string;
  starterPackUrl: string;
}

export function levelsForMode(mode: SimMode): readonly SimLevelId[] {
  return mode === 'quick4' ? LEVEL_ORDER_QUICK4 : LEVEL_ORDER_FULL5;
}

export function createSimSession(mode: SimMode = 'full5'): SimSessionState {
  const levels = levelsForMode(mode);
  const records = {} as Record<SimLevelId, SimLevelRecord>;
  for (const id of LEVEL_ORDER_FULL5) {
    records[id] = {
      levelId: id,
      completed: false,
      mistakes: 0,
      elapsedSec: 0,
      easterEggTriggered: false,
    };
  }
  return {
    mode,
    levels,
    currentIndex: 0,
    subStep: 0,
    levelElapsedSec: 0,
    totalElapsedSec: 0,
    mistakes: 0,
    score: 0,
    splitFeeSavedRmb: 0,
    menuLensActive: false,
    menuTeaFeeRemoved: false,
    menuBrightFaceShown: false,
    lastFeedbackKind: 'idle',
    lastFeedbackCode: 'ready',
    voiceBannerZh: null,
    completed: false,
    records,
  };
}

export function currentLevelId(state: SimSessionState): SimLevelId | null {
  if (state.completed) return null;
  return state.levels[state.currentIndex] ?? null;
}

export function advanceSimClock(state: SimSessionState, deltaSec = 1): SimSessionState {
  if (state.completed || deltaSec <= 0) return state;
  const active = currentLevelId(state);
  if (!active) return state;
  const limit = LEVEL_TIME_LIMIT_SEC[active];
  const nextLevelElapsed = Math.min(limit, state.levelElapsedSec + deltaSec);
  const actualDelta = nextLevelElapsed - state.levelElapsedSec;
  return {
    ...state,
    levelElapsedSec: nextLevelElapsed,
    totalElapsedSec: state.totalElapsedSec + Math.max(actualDelta, deltaSec),
    records: {
      ...state.records,
      [active]: {
        ...state.records[active],
        elapsedSec: state.records[active].elapsedSec + deltaSec,
      },
    },
  };
}

function recordMistake(
  state: SimSessionState,
  levelId: SimLevelId,
  feedbackCode: string,
): SimSessionState {
  return {
    ...state,
    mistakes: state.mistakes + 1,
    score: Math.max(0, state.score - 25),
    lastFeedbackKind: 'mistake',
    lastFeedbackCode: feedbackCode,
    records: {
      ...state.records,
      [levelId]: {
        ...state.records[levelId],
        mistakes: state.records[levelId].mistakes + 1,
      },
    },
  };
}

function finishCurrentLevel(
  state: SimSessionState,
  levelId: SimLevelId,
  feedbackKind: 'success' | 'easter_egg',
  feedbackCode: string,
  extra: Partial<SimSessionState> = {},
  easterEgg = false,
): SimSessionState {
  const limit = LEVEL_TIME_LIMIT_SEC[levelId];
  const timeBonus = Math.max(10, Math.round((limit - Math.min(limit, state.levelElapsedSec)) * 2));
  const nextIndex = state.currentIndex + 1;
  const isAllDone = nextIndex >= state.levels.length;
  return {
    ...state,
    ...extra,
    currentIndex: isAllDone ? state.levels.length : nextIndex,
    subStep: 0,
    levelElapsedSec: 0,
    score: state.score + 200 + timeBonus + (easterEgg ? 50 : 0),
    lastFeedbackKind: feedbackKind,
    lastFeedbackCode: feedbackCode,
    completed: isAllDone,
    records: {
      ...state.records,
      [levelId]: {
        ...state.records[levelId],
        completed: true,
        easterEggTriggered: state.records[levelId].easterEggTriggered || easterEgg,
      },
    },
  };
}

export function applySimAction(state: SimSessionState, action: SimAction): SimSessionState {
  if (state.completed) return state;
  const active = currentLevelId(state);
  if (!active) return state;

  switch (active) {
    case 'pay_scan': {
      if (state.subStep === 0) {
        if (action.type === 'pay_confirm_28') {
          return {
            ...state,
            subStep: 1,
            score: state.score + 80,
            lastFeedbackKind: 'success',
            lastFeedbackCode: 'pay_28_paid',
            voiceBannerZh: LEVEL1_VOICE_CONFIRM_ZH,
          };
        }
        if (action.type === 'pay_try_cash') {
          return recordMistake(state, active, 'pay_cash_no_change');
        }
        return state;
      }
      if (action.type === 'pay_split_240') {
        return finishCurrentLevel(
          state,
          active,
          'easter_egg',
          'pay_split_saved_fee',
          {
            splitFeeSavedRmb: LEVEL1_FEE_SAVED_RMB,
            voiceBannerZh: '已分两笔各120元支付，省下7.20元手续费！',
          },
          true,
        );
      }
      if (action.type === 'pay_single_240') {
        return recordMistake(state, active, 'pay_240_3pct_fee_trap');
      }
      return state;
    }

    case 'hsr_gate': {
      if (state.subStep === 0) {
        if (action.type === 'hsr_choose_lane') {
          if (action.lane === 'manual_passport') {
            return {
              ...state,
              subStep: 1,
              score: state.score + 80,
              lastFeedbackKind: 'success',
              lastFeedbackCode: 'hsr_passport_gate_ok',
              voiceBannerZh: '外籍护照核验通过，请按绿色地标前往04号车厢。',
            };
          }
          return recordMistake(state, active, 'hsr_mainland_id_blocked');
        }
        return state;
      }
      if (action.type === 'hsr_choose_color') {
        if (action.color === LEVEL2_CORRECT_PLATFORM_COLOR) {
          return finishCurrentLevel(state, active, 'success', 'hsr_car04_boarded', {
            voiceBannerZh: '04号车厢绿色地标核对完成，顺利登车！',
          });
        }
        return recordMistake(state, active, 'hsr_wrong_color_zone');
      }
      return state;
    }

    case 'menu_decode': {
      if (action.type === 'menu_toggle_lens') {
        return {
          ...state,
          menuLensActive: true,
          lastFeedbackKind: 'info',
          lastFeedbackCode: 'menu_lens_revealed',
        };
      }
      if (action.type === 'menu_toggle_tea_fee') {
        return {
          ...state,
          menuTeaFeeRemoved: !state.menuTeaFeeRemoved,
          lastFeedbackKind: 'info',
          lastFeedbackCode: state.menuTeaFeeRemoved ? 'menu_tea_fee_restored' : 'menu_tea_fee_removed',
        };
      }
      if (state.subStep === 0 && action.type === 'menu_choose_dish') {
        if (!state.menuLensActive) {
          return recordMistake(state, active, 'menu_use_lens_first');
        }
        if (action.dish === 'peanut_noodles') {
          return recordMistake(state, active, 'menu_peanut_allergen_trap');
        }
        if (action.dish === 'lard_rice') {
          return recordMistake(state, active, 'menu_lard_allergen_trap');
        }
        if (!state.menuTeaFeeRemoved) {
          return recordMistake(state, active, 'menu_tea_fee_still_checked');
        }
        return {
          ...state,
          subStep: 1,
          score: state.score + 90,
          lastFeedbackKind: 'success',
          lastFeedbackCode: 'menu_safe_order_ready',
          voiceBannerZh: null,
        };
      }
      if (state.subStep === 1 && action.type === 'menu_show_brightface') {
        return finishCurrentLevel(state, active, 'success', 'menu_brightface_shown', {
          menuBrightFaceShown: true,
        });
      }
      return state;
    }

    case 'ride_code': {
      if (state.subStep === 0 && action.type === 'ride_choose_tail4') {
        if (action.code === LEVEL4_VIRTUAL_TAIL4) {
          return {
            ...state,
            subStep: 1,
            score: state.score + 80,
            lastFeedbackKind: 'success',
            lastFeedbackCode: 'ride_tail4_matched',
            voiceBannerZh: '尾号7392核对正确，请核对车牌后上车。',
          };
        }
        return recordMistake(state, active, 'ride_tail4_mismatch');
      }
      if (state.subStep === 1 && action.type === 'ride_choose_plate') {
        if (action.plate === LEVEL4_VIRTUAL_PLATE) {
          return finishCurrentLevel(state, active, 'success', 'ride_plate_verified', {
            voiceBannerZh: '已核对沪A·D8829，系好安全带出发！',
          });
        }
        return recordMistake(state, active, 'ride_plate_mismatch');
      }
      return state;
    }

    case 'airport_nia': {
      if (state.subStep === 0 && action.type === 'nia_choose_portal') {
        if (action.portal === 'official_free') {
          return {
            ...state,
            subStep: 1,
            score: state.score + 85,
            lastFeedbackKind: 'success',
            lastFeedbackCode: 'nia_official_free_ok',
            voiceBannerZh: '官方免费入境卡核对完成，前往退税海关查验。',
          };
        }
        if (action.portal === 'fake_paid_49') {
          return recordMistake(state, active, 'nia_fake_paid_phishing');
        }
        return recordMistake(state, active, 'nia_unlicensed_tout');
      }
      if (state.subStep === 1 && action.type === 'tax_choose_step') {
        if (action.step === 'customs_verify_before_bagdrop') {
          return finishCurrentLevel(state, active, 'success', 'tax_customs_verified', {
            voiceBannerZh: '离境海关核销完成，信用卡预授权已释放！',
          });
        }
        if (action.step === 'skip_customs_board') {
          return recordMistake(state, active, 'tax_clawback_trap');
        }
        return recordMistake(state, active, 'tax_checked_bag_trap');
      }
      return state;
    }
  }
}

const PII_PATTERNS: Array<{ reason: string; regex: RegExp }> = [
  // Complete emails AND truncated/fragmented @-email handles (after NFKC, covers fullwidth ＠)
  { reason: 'email', regex: /(?:[A-Z0-9._%+-]+@[A-Z0-9.-]*)|(?:@[A-Z0-9.-]+\.[A-Z]{2,})/i },
  // Phone numbers & bank/card sequences across dot, hyphen, en/em dash, space, parens
  { reason: 'phone_or_card', regex: /(?:\+?\d(?:[\s.\-–—−_()·•/]*\d){6,})/ },
  // Passport / national ID codes (with optional separator after prefix) and explicit keywords
  { reason: 'passport_or_id', regex: /\b[A-Z]{1,2}[\s.\-–—]?\d{6,9}\b|护照|passport|身份证|居民证/i },
  // Hotel room / suite / apartment numbers
  { reason: 'room_number', regex: /\b(?:room|rm|suite|apt|unit)\s*#?\s*\d{2,5}\b|房号|房间\s*\d+/i },
  // WeChat IDs & social handles (wxid_*, wechat:, vx:, v信, 微信/微信号)
  {
    reason: 'wechat_handle',
    regex: /\bwxid_[A-Z0-9_-]{3,}\b|\b(?:wechat|vx|weixin)\s*[:#\-]?\s*[A-Z0-9_.\-]{3,}|(?:v信|微信(?:号)?)\s*[:#\-]?\s*[A-Z0-9_.\-]{2,}|v信|微信号/i,
  },
  { reason: 'url', regex: /https?:\/\/|www\./i },
];

function normalizeForPiiCheck(raw: string): string {
  return raw
    .normalize('NFKC')
    .replace(/[\p{Cf}\u00AD]/gu, '')
    .replace(/[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]/g, '-')
    .replace(/[\u00B7\u2022\u2024\u2027\u3002\uFF0E]/g, '.')
    .replace(/[\s\u00A0\u2000-\u200A\u202F\u205F\u3000]+/g, ' ')
    .trim();
}

export function detectStampPii(raw: string): string[] {
  const normalized = normalizeForPiiCheck(raw);
  const hits: string[] = [];
  for (const { reason, regex } of PII_PATTERNS) {
    if (regex.test(normalized)) {
      hits.push(reason);
    }
  }
  // Catch fragmented 7+ digit sequences (e.g. spaced phone/card/ID numbers)
  const digitCount = (normalized.match(/\d/g) || []).length;
  if (digitCount >= 7 && !hits.includes('phone_or_card')) {
    hits.push('phone_or_card');
  }
  return hits;
}

function stripUnsafeCharsCodePointSafe(raw: string, maxCodePoints: number): string {
  // Strip format chars (\p{Cf}), soft hyphen (\u00AD), XML-illegal control chars, and HTML/XML metachars.
  const withoutFormat = raw
    .replace(/[\p{Cf}\u00AD]/gu, '')
    .replace(/[\u0000-\u001F\u007F-\u009F<>`"'\\]/g, '');
  // Iterate by Unicode code points (Array.from) & drop unpaired lone surrogates (0xD800..0xDFFF).
  const safeCodePoints: string[] = [];
  for (const ch of Array.from(withoutFormat)) {
    const cp = ch.codePointAt(0);
    if (cp === undefined || (cp >= 0xd800 && cp <= 0xdfff)) continue;
    safeCodePoints.push(ch);
  }
  const collapsed = safeCodePoints.join('').replace(/\s+/g, ' ').trim();
  return Array.from(collapsed).slice(0, maxCodePoints).join('');
}

export function sanitizeStampInput(
  rawNickname: string | null | undefined,
  rawCity: string | null | undefined,
  fallbackNickname = 'Explorer',
  fallbackCity = 'Shanghai',
): StampSanitizeResult {
  const fullNick = rawNickname || '';
  const fullCity = rawCity || '';
  // CRITICAL: Evaluate PII on the FULL untruncated input BEFORE code-point truncation!
  const nickPii = fullNick.trim() ? detectStampPii(fullNick) : [];
  const cityPii = fullCity.trim() ? detectStampPii(fullCity) : [];
  const nickClean = nickPii.length === 0 ? stripUnsafeCharsCodePointSafe(fullNick, 18) : '';
  const cityClean = cityPii.length === 0 ? stripUnsafeCharsCodePointSafe(fullCity, 24) : '';
  const blockedReasons = [...new Set([...nickPii, ...cityPii])];
  return {
    nickname: nickClean || fallbackNickname,
    departureCity: cityClean || fallbackCity,
    piiBlocked: blockedReasons.length > 0,
    blockedReasons,
  };
}

export function computeRankTier(state: SimSessionState): { rank: SimRankTier; percentileTopPct: number } {
  const fastThreshold = state.mode === 'quick4' ? 110 : 145;
  if (state.mistakes === 0 && state.totalElapsedSec <= fastThreshold) {
    return { rank: 'S', percentileTopPct: 5 };
  }
  if (state.mistakes <= 2) {
    return { rank: 'A', percentileTopPct: 18 };
  }
  return { rank: 'B', percentileTopPct: 38 };
}

export function findWeakestLevel(state: SimSessionState): SimLevelId | null {
  let worst: SimLevelId | null = null;
  let worstMistakes = 0;
  for (const id of state.levels) {
    const rec = state.records[id];
    if (rec && rec.mistakes > worstMistakes) {
      worstMistakes = rec.mistakes;
      worst = id;
    }
  }
  return worst;
}

// Deterministic non-PII opaque attribution tag (zero user input / zero PII).
export function computeAnonymousRef(params: {
  locale: ToolLocale;
  mode: SimMode;
  rank: SimRankTier;
  elapsedSec: number;
  score: number;
}): string {
  const seed = `g2c.sim.v1:${params.locale}:${params.mode}:${params.rank}:${params.elapsedSec}:${params.score}`;
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b1;
  for (let i = 0; i < seed.length; i += 1) {
    const ch = seed.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ (ch + i), 0x85ebca6b) >>> 0;
  }
  return `${h1.toString(16).padStart(8, '0')}${h2.toString(16).padStart(8, '0')}`.slice(0, 10);
}

export function buildSimAttributionUrl(params: {
  locale: ToolLocale;
  mode: SimMode;
  rank: SimRankTier;
  elapsedSec: number;
  anonymousRef: string;
}): string {
  const safeSec = Math.max(1, Math.min(999, Math.round(params.elapsedSec || 1)));
  const safeRef = /^[0-9a-f]{8,16}$/.test(params.anonymousRef) ? params.anonymousRef : '0000000000';
  const qs = new URLSearchParams({
    l: params.locale,
    m: params.mode,
    r: params.rank,
    s: String(safeSec),
    ref: safeRef,
  });
  return `https://go2china.space/r/sim?${qs.toString()}`;
}

export function evaluateSimStamp(
  state: SimSessionState,
  locale: ToolLocale,
  rawNickname?: string,
  rawCity?: string,
  fallbackNickname = 'Explorer',
  fallbackCity = 'Shanghai',
): SimStampSummary {
  const { rank, percentileTopPct } = computeRankTier(state);
  const sanitized = sanitizeStampInput(rawNickname, rawCity, fallbackNickname, fallbackCity);
  const clearedLevels = state.levels.filter((id) => state.records[id]?.completed).length;
  const elapsed = Math.max(1, Math.round(state.totalElapsedSec || 1));
  const anonymousRef = computeAnonymousRef({
    locale,
    mode: state.mode,
    rank,
    elapsedSec: elapsed,
    score: state.score,
  });
  const universalLinkUrl = buildSimAttributionUrl({
    locale,
    mode: state.mode,
    rank,
    elapsedSec: elapsed,
    anonymousRef,
  });
  const starterPackUrl = `https://go2china.space/start?from=sim&l=${encodeURIComponent(locale)}&r=${rank}&ref=${anonymousRef}`;

  return {
    mode: state.mode,
    locale,
    rank,
    percentileTopPct,
    clearedLevels,
    totalLevels: state.levels.length,
    totalElapsedSec: elapsed,
    mistakes: state.mistakes,
    score: state.score,
    feeSavedRmb: state.splitFeeSavedRmb,
    weakestLevel: findWeakestLevel(state),
    nickname: sanitized.nickname,
    departureCity: sanitized.departureCity,
    anonymousRef,
    universalLinkUrl,
    starterPackUrl,
  };
}

export interface SimQrMatrix {
  version: number;
  size: number;
  ecLevel: 'M';
  mask: number;
  modules: boolean[][];
}

export function encodeSimStampQr(universalLinkUrl: string): SimQrMatrix {
  return encodeQrCodeIso18004(universalLinkUrl) as SimQrMatrix;
}

function escapeXml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// Standalone 9:16 (1080x1920) SVG exporter for crisp sharing/download with genuine ISO/IEC 18004 QR path.
export function buildPassportStampSvgString(
  stamp: SimStampSummary,
  labels: {
    brandTitle: string;
    stampBadge: string;
    rankHeadline: string;
    speedLabel: string;
    clearedLabel: string;
    feeSavedLabel: string;
    scanCta: string;
    disclaimer: string;
  },
): string {
  const qr = encodeSimStampQr(stamp.universalLinkUrl);
  const quiet = 4;
  const qrTotal = qr.size + quiet * 2;
  const qrDrawPx = 260;
  const cell = qrDrawPx / qrTotal;
  const qrX = 710;
  const qrY = 1470;
  const qrSegments: string[] = [];
  for (let r = 0; r < qr.size; r += 1) {
    for (let c = 0; c < qr.size; c += 1) {
      if (!qr.modules[r][c]) continue;
      const x = (qrX + (c + quiet) * cell).toFixed(2);
      const y = (qrY + (r + quiet) * cell).toFixed(2);
      const w = (cell + 0.08).toFixed(2);
      qrSegments.push(`M${x},${y}h${w}v${w}h-${w}z`);
    }
  }

  const mm = Math.floor(stamp.totalElapsedSec / 60);
  const ss = String(stamp.totalElapsedSec % 60).padStart(2, '0');
  const timeStr = `${mm}m ${ss}s`;
  const ctaChars = Array.from(labels.scanCta);
  const ctaDisplay = ctaChars.length > 34 ? `${ctaChars.slice(0, 33).join('')}…` : labels.scanCta;

  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1920" viewBox="0 0 1080 1920" role="img">',
    '<defs>',
    '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">',
    '<stop offset="0%" stop-color="#FAF6EF"/>',
    '<stop offset="100%" stop-color="#F2E7DC"/>',
    '</linearGradient>',
    '</defs>',
    '<rect width="1080" height="1920" fill="url(#bg)"/>',
    '<rect x="48" y="48" width="984" height="1824" rx="44" fill="#FFFFFF" stroke="#E4DACB" stroke-width="4"/>',
    '<rect x="84" y="84" width="912" height="1752" rx="28" fill="none" stroke="#C0352B" stroke-width="2" stroke-dasharray="10 10" opacity="0.35"/>',
    `<text x="120" y="176" font-family="system-ui,-apple-system,sans-serif" font-size="34" font-weight="700" fill="#C0352B" letter-spacing="4">${escapeXml(labels.brandTitle)}</text>`,
    `<text x="120" y="266" font-family="Georgia,serif" font-size="74" font-weight="700" fill="#1F1A15">${escapeXml(labels.stampBadge)}</text>`,
    `<text x="120" y="340" font-family="system-ui,-apple-system,sans-serif" font-size="36" font-weight="600" fill="#564E47">${escapeXml(stamp.nickname)} · ${escapeXml(stamp.departureCity)}</text>`,
    // Circular red passport stamp emblem
    '<g transform="translate(540,700) rotate(-8)">',
    '<circle cx="0" cy="0" r="245" fill="#C0352B" fill-opacity="0.06" stroke="#C0352B" stroke-width="10"/>',
    '<circle cx="0" cy="0" r="218" fill="none" stroke="#C0352B" stroke-width="3" stroke-dasharray="12 8"/>',
    `<text x="0" y="-65" text-anchor="middle" font-family="system-ui,sans-serif" font-size="36" font-weight="700" fill="#C0352B" letter-spacing="5">CHINA READY</text>`,
    `<text x="0" y="46" text-anchor="middle" font-family="Georgia,serif" font-size="148" font-weight="700" fill="#C0352B">${escapeXml(stamp.rank)}</text>`,
    `<text x="0" y="122" text-anchor="middle" font-family="system-ui,sans-serif" font-size="34" font-weight="700" fill="#145C42">${escapeXml(`TOP ${stamp.percentileTopPct}%`)}</text>`,
    '<text x="0" y="170" text-anchor="middle" font-family="system-ui,sans-serif" font-size="24" font-weight="600" fill="#564E47">GO2CHINA.SPACE/SIM</text>',
    '</g>',
    `<text x="540" y="1040" text-anchor="middle" font-family="system-ui,sans-serif" font-size="38" font-weight="700" fill="#1F1A15">${escapeXml(labels.rankHeadline)}</text>`,
    // Metrics cards
    '<rect x="120" y="1110" width="260" height="170" rx="24" fill="#FAF6EF" stroke="#E4DACB" stroke-width="2"/>',
    `<text x="250" y="1175" text-anchor="middle" font-family="system-ui,sans-serif" font-size="26" fill="#564E47">${escapeXml(labels.clearedLabel)}</text>`,
    `<text x="250" y="1245" text-anchor="middle" font-family="system-ui,sans-serif" font-size="52" font-weight="700" fill="#145C42">${stamp.clearedLevels}/${stamp.totalLevels}</text>`,
    '<rect x="410" y="1110" width="260" height="170" rx="24" fill="#FAF6EF" stroke="#E4DACB" stroke-width="2"/>',
    `<text x="540" y="1175" text-anchor="middle" font-family="system-ui,sans-serif" font-size="26" fill="#564E47">${escapeXml(labels.speedLabel)}</text>`,
    `<text x="540" y="1245" text-anchor="middle" font-family="system-ui,sans-serif" font-size="52" font-weight="700" fill="#1F1A15">${escapeXml(timeStr)}</text>`,
    '<rect x="700" y="1110" width="260" height="170" rx="24" fill="#FAF6EF" stroke="#E4DACB" stroke-width="2"/>',
    `<text x="830" y="1175" text-anchor="middle" font-family="system-ui,sans-serif" font-size="26" fill="#564E47">${escapeXml(labels.feeSavedLabel)}</text>`,
    `<text x="830" y="1245" text-anchor="middle" font-family="system-ui,sans-serif" font-size="52" font-weight="700" fill="#C0352B">¥${stamp.feeSavedRmb.toFixed(2)}</text>`,
    // Bottom QR & attribution block (left column x=120..680, QR x=710..970 y=1470..1730, disclaimer below at y=1806)
    '<line x1="120" y1="1425" x2="960" y2="1425" stroke="#E4DACB" stroke-width="2"/>',
    `<text x="120" y="1528" font-family="system-ui,sans-serif" font-size="28" font-weight="700" fill="#1F1A15">${escapeXml(ctaDisplay)}</text>`,
    '<text x="120" y="1588" font-family="system-ui,sans-serif" font-size="24" fill="#564E47">go2china.space/sim · go2china.space/start</text>',
    `<text x="120" y="1640" font-family="system-ui,sans-serif" font-size="22" fill="#866116">Ref: ${escapeXml(stamp.anonymousRef)} · Zero PII</text>`,
    `<rect x="${qrX}" y="${qrY}" width="${qrDrawPx}" height="${qrDrawPx}" rx="12" fill="#FFFFFF" stroke="#E4DACB" stroke-width="2"/>`,
    `<path d="${qrSegments.join('')}" fill="#111111"/>`,
    `<text x="540" y="1806" text-anchor="middle" font-family="system-ui,sans-serif" font-size="20" fill="#625565">${escapeXml(labels.disclaimer)}</text>`,
    '</svg>',
  ].join('');
}
