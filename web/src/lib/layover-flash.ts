// Transit Flash (#B01): 6-24h International Layover Dynamic Turnback & Micro-Route Engine.
// Pure deterministic TypeScript module (zero DOM, zero LLM, zero network, zero PII).
// Mirrors backend/feasibility/cj_feasibility/layover_flash.py 1:1.

import { evaluateVisaEligibility, type ArrivalRulesData, type VisaOutcomeCode } from './visa-checker.ts';

export type LayoverHubCode = 'PVG' | 'PKX' | 'PEK' | 'CAN' | 'TFU' | 'HKG';
export type MicroRouteTier = 2.5 | 4.5 | 7.0;
export type LayoverDecision = 'enter_city_flash' | 'stay_airside_fail_closed';
export type LayoverBlockReason =
  | 'layover_exceeds_24h'
  | 'roundtrip_a_cn_a_ineligible_for_transit'
  | 'nationality_not_verified_fail_closed'
  | 'visa_not_eligible_fail_closed'
  | 'net_city_window_below_3_5h';

export const DEFAULT_INTL_CHECKIN_SECURITY_BUFFER_MINS = 150;
export const CONGESTION_NUMERATOR = 135;
export const CONGESTION_DENOMINATOR = 100;
export const DEFAULT_LUGGAGE_PICKUP_MINS = 20;
export const MIN_NET_CITY_WINDOW_MINS = 210; // 3.5h hard fail-closed floor
export const MAX_LAYOVER_MINS = 1440; // 24h hard fail-closed ceiling
export const TURNBACK_ALERT_LEAD_MINS = 30;
export const INBOUND_EXIT_CHECKED_THROUGH_MINS = 45;
export const INBOUND_EXIT_RECLAIM_BAGS_MINS = 75;

// Unified cross-platform bounds (aligned with Backend & iOS)
export const MIN_ARRIVAL_DELAY_MINS = 0;
export const MAX_ARRIVAL_DELAY_MINS = 480;
export const MIN_LIVE_TRANSFER_MINS = 15;
export const MAX_LIVE_TRANSFER_MINS = 150;

export const LAYOVER_DRIVER_GREETING_ZH = '师傅您好，请送我到：';
export const LAYOVER_DRIVER_NOTE_ZH = '我要赶国际航班，请走最快路线。';
export const LAYOVER_DRIVER_CLOSING_ZH = '谢谢！';

export interface LuggageStorageSpot {
  id: string;
  terminal: string;
  hours: string;
  priceAnchor: string;
  qrLockerSupported: boolean;
}

export interface MicroRoutePlan {
  id: string;
  tierHours: MicroRouteTier;
  minNetWindowMins: number;
  maxRadiusFromExpressMins: number;
}

export interface AirsideOption {
  id: string;
  category: 'lounge' | 'rest' | 'dining';
  location: string;
  priceAnchor: string;
  sellerName: string;
}

export interface UnbundledServiceItem {
  itemId: string;
  category: string;
  sellerName: string;
  priceAnchor: string;
  bundled: false;
}

export interface BrightFaceDriverCard {
  greetingZh: string;
  mainZh: string;
  addressZh: string;
  noteZh: string;
  closingZh: string;
}

export interface LayoverHubSpec {
  code: LayoverHubCode;
  cityKey: string;
  isMainlandCn: boolean;
  defaultTerminal: string;
  terminals: readonly string[];
  driverCardMainZh: Readonly<Record<string, string>>;
  driverCardAddressZh: Readonly<Record<string, string>>;
  defaultLiveTransferMins: number;
  lastExpressToAirport: string;
  expressFareAnchor: string;
  expressOperator: string;
  luggageSpots: readonly LuggageStorageSpot[];
  microRoutes: readonly MicroRoutePlan[];
  airsideOptions: readonly AirsideOption[];
}

export const LAYOVER_HUBS: Readonly<Record<LayoverHubCode, LayoverHubSpec>> = {
  PVG: {
    code: 'PVG',
    cityKey: 'CN_310000',
    isMainlandCn: true,
    defaultTerminal: 'T2',
    terminals: ['T1', 'T2'],
    driverCardMainZh: {
      T1: '上海浦东国际机场1号航站楼（国际出发）',
      T2: '上海浦东国际机场2号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T1: '上海市浦东新区迎宾高速6000号（1号航站楼出发层）',
      T2: '上海市浦东新区迎宾高速6000号（2号航站楼出发层）',
    },
    defaultLiveTransferMins: 38,
    lastExpressToAirport: '21:40 (Maglev) / 22:00 (Line 2)',
    expressFareAnchor: 'RMB 50 Maglev + RMB 4–6 Metro',
    expressOperator: 'Shanghai Maglev & Shanghai Metro',
    luggageSpots: [
      { id: 'pvg-t1', terminal: 'T1', hours: '06:00–23:00', priceAnchor: 'RMB 15–50 / bag / day', qrLockerSupported: true },
      { id: 'pvg-t2', terminal: 'T2', hours: '24h (T2 3F A)', priceAnchor: 'RMB 15–50 / bag / day', qrLockerSupported: true },
    ],
    microRoutes: [
      { id: 'pvg-2.5', tierHours: 2.5, minNetWindowMins: 210, maxRadiusFromExpressMins: 12 },
      { id: 'pvg-4.5', tierHours: 4.5, minNetWindowMins: 270, maxRadiusFromExpressMins: 15 },
      { id: 'pvg-7.0', tierHours: 7.0, minNetWindowMins: 420, maxRadiusFromExpressMins: 15 },
    ],
    airsideOptions: [
      { id: 'pvg-lounge', category: 'lounge', location: 'T2 D69 / D73', priceAnchor: 'RMB 220–360 / 3h', sellerName: 'Airport Lounge / DragonPass' },
      { id: 'pvg-rest', category: 'rest', location: 'T1–T2 Walkway & T2', priceAnchor: 'RMB 180–450 / 3–4h', sellerName: 'Airport Rest Pod / Hotel Operator' },
      { id: 'pvg-dining', category: 'dining', location: 'T2 Intl Departures', priceAnchor: 'RMB 55–120 / meal', sellerName: 'PVG Terminal Restaurants' },
    ],
  },
  PKX: {
    code: 'PKX',
    cityKey: 'CN_110000',
    isMainlandCn: true,
    defaultTerminal: 'Main',
    terminals: ['Main'],
    driverCardMainZh: {
      Main: '北京大兴国际机场（国际出发）',
    },
    driverCardAddressZh: {
      Main: '北京市大兴区榆垡镇苑景路北京大兴国际机场（4层国际出发）',
    },
    defaultLiveTransferMins: 42,
    lastExpressToAirport: '22:30 (Caoqiao -> PKX)',
    expressFareAnchor: 'RMB 35 Daxing Express + RMB 4–5 Metro',
    expressOperator: 'Beijing MTR / Beijing Subway',
    luggageSpots: [
      { id: 'pkx-main', terminal: 'Main', hours: '05:30–23:30 / Lockers 24h', priceAnchor: 'RMB 20–50 / bag / day', qrLockerSupported: true },
    ],
    microRoutes: [
      { id: 'pkx-2.5', tierHours: 2.5, minNetWindowMins: 210, maxRadiusFromExpressMins: 12 },
      { id: 'pkx-4.5', tierHours: 4.5, minNetWindowMins: 270, maxRadiusFromExpressMins: 15 },
      { id: 'pkx-7.0', tierHours: 7.0, minNetWindowMins: 420, maxRadiusFromExpressMins: 15 },
    ],
    airsideOptions: [
      { id: 'pkx-rest', category: 'rest', location: 'PKX NE Pier 2F', priceAnchor: 'RMB 380–680 / 3–6h', sellerName: 'Aerotel / Plaza Premium' },
      { id: 'pkx-lounge', category: 'lounge', location: 'PKX Intl 3F–4F', priceAnchor: 'RMB 240–380 / 3h', sellerName: 'Airport Lounge / DragonPass' },
      { id: 'pkx-dining', category: 'dining', location: 'PKX 5F Courtyard & 3F', priceAnchor: 'RMB 60–150 / meal', sellerName: 'PKX Terminal Restaurants' },
    ],
  },
  PEK: {
    code: 'PEK',
    cityKey: 'CN_110000',
    isMainlandCn: true,
    defaultTerminal: 'T3',
    terminals: ['T2', 'T3'],
    driverCardMainZh: {
      T2: '北京首都国际机场2号航站楼（国际出发）',
      T3: '北京首都国际机场3号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T2: '北京市顺义区首都机场2号航站楼（二层国际出发）',
      T3: '北京市顺义区首都机场3号航站楼（四层国际出发）',
    },
    defaultLiveTransferMins: 42,
    lastExpressToAirport: '22:30 (Beixinqiao -> PEK)',
    expressFareAnchor: 'RMB 25 Express + RMB 3–5 Metro',
    expressOperator: 'Beijing Subway',
    luggageSpots: [
      { id: 'pek-t3', terminal: 'T3', hours: '24h', priceAnchor: 'RMB 20–50 / bag / day', qrLockerSupported: true },
      { id: 'pek-t2', terminal: 'T2', hours: '06:00–23:00', priceAnchor: 'RMB 20–50 / bag / day', qrLockerSupported: true },
    ],
    microRoutes: [
      { id: 'pek-2.5', tierHours: 2.5, minNetWindowMins: 210, maxRadiusFromExpressMins: 10 },
      { id: 'pek-4.5', tierHours: 4.5, minNetWindowMins: 270, maxRadiusFromExpressMins: 12 },
      { id: 'pek-7.0', tierHours: 7.0, minNetWindowMins: 420, maxRadiusFromExpressMins: 15 },
    ],
    airsideOptions: [
      { id: 'pek-lounge', category: 'lounge', location: 'T3-E Intl Mezzanine', priceAnchor: 'RMB 220–360 / 3h', sellerName: 'BGS / Airport Lounge Operator' },
      { id: 'pek-rest', category: 'rest', location: 'T3-E Gate E10 Area', priceAnchor: 'RMB 200–480 / 3–4h', sellerName: 'PEK Airside Hourly Lounge' },
      { id: 'pek-dining', category: 'dining', location: 'T3-E Concourse', priceAnchor: 'RMB 50–120 / meal', sellerName: 'PEK Terminal Restaurants' },
    ],
  },
  // [P0-2] Guangzhou Baiyun active terminals are T2 & T3 (old T1 closed for renovation).
  CAN: {
    code: 'CAN',
    cityKey: 'CN_440100',
    isMainlandCn: true,
    defaultTerminal: 'T2',
    terminals: ['T2', 'T3'],
    driverCardMainZh: {
      T2: '广州白云国际机场2号航站楼（国际出发）',
      T3: '广州白云国际机场3号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T2: '广东省广州市白云区机场大道白云国际机场2号航站楼（三层国际出发）',
      T3: '广东省广州市白云区广州白云国际机场3号航站楼（国际出发层）',
    },
    defaultLiveTransferMins: 45,
    lastExpressToAirport: '23:00 (T2 Line 3) · Verify T3 intercity / Gaozeng shuttle',
    expressFareAnchor: 'RMB 7–8 (T2 Line 3) / Intercity or Shuttle (T3)',
    expressOperator: 'Guangzhou Metro & Guangdong Intercity Rail',
    luggageSpots: [
      { id: 'can-t2', terminal: 'T2', hours: '05:30–23:30', priceAnchor: 'RMB 15–45 / bag / day', qrLockerSupported: true },
      { id: 'can-t3', terminal: 'T3', hours: 'Verify on-site T3 hours / Lockers 24h', priceAnchor: 'RMB 15–45 / bag / day', qrLockerSupported: true },
    ],
    microRoutes: [
      { id: 'can-2.5', tierHours: 2.5, minNetWindowMins: 210, maxRadiusFromExpressMins: 10 },
      { id: 'can-4.5', tierHours: 4.5, minNetWindowMins: 270, maxRadiusFromExpressMins: 15 },
      { id: 'can-7.0', tierHours: 7.0, minNetWindowMins: 420, maxRadiusFromExpressMins: 15 },
    ],
    airsideOptions: [
      { id: 'can-lounge', category: 'lounge', location: 'T2 / T3 Intl Concourse', priceAnchor: 'RMB 200–350 / 3h', sellerName: 'Airport Lounge / DragonPass' },
      { id: 'can-rest', category: 'rest', location: 'T2 / T3 GTC & Airside', priceAnchor: 'RMB 120–320 / 3h', sellerName: 'CAN Airport Rest Pod Operator' },
      { id: 'can-dining', category: 'dining', location: 'T2 / T3 Intl Atrium', priceAnchor: 'RMB 48–110 / meal', sellerName: 'CAN Terminal Restaurants' },
    ],
  },
  TFU: {
    code: 'TFU',
    cityKey: 'CN_510100',
    isMainlandCn: true,
    defaultTerminal: 'T1',
    terminals: ['T1', 'T2'],
    driverCardMainZh: {
      T1: '成都天府国际机场1号航站楼（国际出发）',
      T2: '成都天府国际机场2号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T1: '四川省成都市简阳市空港大道天府国际机场1号航站楼（四层国际出发）',
      T2: '四川省成都市简阳市空港大道天府国际机场2号航站楼（四层国际出发）',
    },
    defaultLiveTransferMins: 48,
    lastExpressToAirport: '23:00 (South Station -> TFU Line 18)',
    expressFareAnchor: 'RMB 11–13 (Line 18 Express)',
    expressOperator: 'Chengdu Metro',
    luggageSpots: [
      { id: 'tfu-t1', terminal: 'T1', hours: '05:00–24:00 / Lockers 24h', priceAnchor: 'RMB 15–40 / bag / day', qrLockerSupported: true },
      { id: 'tfu-t2', terminal: 'T2', hours: '05:00–24:00', priceAnchor: 'RMB 15–40 / bag / day', qrLockerSupported: true },
    ],
    microRoutes: [
      { id: 'tfu-2.5', tierHours: 2.5, minNetWindowMins: 210, maxRadiusFromExpressMins: 10 },
      { id: 'tfu-4.5', tierHours: 4.5, minNetWindowMins: 270, maxRadiusFromExpressMins: 15 },
      { id: 'tfu-7.0', tierHours: 7.0, minNetWindowMins: 420, maxRadiusFromExpressMins: 15 },
    ],
    airsideOptions: [
      { id: 'tfu-lounge', category: 'lounge', location: 'T1 Intl Airside 3F', priceAnchor: 'RMB 200–320 / 3h', sellerName: 'TFU Lounge / DragonPass' },
      { id: 'tfu-rest', category: 'rest', location: 'GTC Central Hub', priceAnchor: 'RMB 280–520 / 4h', sellerName: 'TFU Airport Hotel Operator' },
      { id: 'tfu-dining', category: 'dining', location: 'T1 Intl Concourse', priceAnchor: 'RMB 45–100 / meal', sellerName: 'TFU Terminal Restaurants' },
    ],
  },
  HKG: {
    code: 'HKG',
    cityKey: 'CN_810000',
    isMainlandCn: false,
    defaultTerminal: 'T1',
    terminals: ['T1'],
    driverCardMainZh: {
      T1: '香港国际机场一号客运大楼（离境大堂）',
    },
    driverCardAddressZh: {
      T1: '香港大屿山赤鱲角香港国际机场一号客运大楼（七层离境大堂）',
    },
    defaultLiveTransferMins: 28,
    lastExpressToAirport: '00:48 (Hong Kong Station -> HKG)',
    expressFareAnchor: 'HK$110 (Octopus / contactless)',
    expressOperator: 'MTR Corporation (Airport Express)',
    luggageSpots: [
      { id: 'hkg-t1', terminal: 'T1', hours: '05:30–01:30', priceAnchor: 'HK$14/hr or HK$165/day', qrLockerSupported: false },
    ],
    microRoutes: [
      { id: 'hkg-2.5', tierHours: 2.5, minNetWindowMins: 210, maxRadiusFromExpressMins: 10 },
      { id: 'hkg-4.5', tierHours: 4.5, minNetWindowMins: 270, maxRadiusFromExpressMins: 15 },
      { id: 'hkg-7.0', tierHours: 7.0, minNetWindowMins: 420, maxRadiusFromExpressMins: 15 },
    ],
    airsideOptions: [
      { id: 'hkg-lounge', category: 'lounge', location: 'T1 Gates 1 / 35 / 60', priceAnchor: 'HK$640 / 3h', sellerName: 'Plaza Premium Lounge' },
      { id: 'hkg-rest', category: 'rest', location: 'T1 Level 6 Gate 35', priceAnchor: 'HK$250–680 / 1–3h', sellerName: 'Aerotel / Plaza Premium' },
      { id: 'hkg-dining', category: 'dining', location: 'T1 Level 7 East Hall', priceAnchor: 'HK$85–180 / meal', sellerName: 'HKG Terminal Restaurants' },
    ],
  },
};

export const LAYOVER_HUB_ORDER: readonly LayoverHubCode[] = ['PVG', 'PKX', 'PEK', 'CAN', 'TFU', 'HKG'];

export interface LayoverEvalInput {
  hubCode: LayoverHubCode;
  terminal?: string;
  /** HH:MM 24-hour local airport clock (e.g. "08:00") */
  arrivalClock: string;
  /** HH:MM 24-hour local airport clock (e.g. "18:00"); <= arrivalClock rolls to next day (+1440m). */
  nextDepartureClock: string;
  /** Optional explicit total scheduled layover hours override (for testing >24h multi-day layover guard). */
  extraLayoverDays?: number;
  /** Optional inbound arrival delay in minutes (clamped to 0..480). */
  arrivalDelayMins?: number;
  /** Live airport-to-city express/taxi minutes (clamped to 15..150). */
  liveTransferMins?: number;
  bagsCheckedThrough: boolean;
  usesLuggageStorage: boolean;
  /** True when itinerary is A -> CN -> A roundtrip (ineligible for Mainland 240h transit). */
  isRoundtripACnA: boolean;
  /** ISO-2 passport country code (e.g. 'US', 'DE', 'GB', 'OTHER') evaluated against arrival_rules on Mainland hubs. */
  nationalityCode?: string;
}

export interface LayoverEvalResult {
  hub: LayoverHubSpec;
  terminal: string;
  arrivalMins: number;
  effectiveArrivalMins: number;
  nextDepartureMins: number;
  arrivalDelayMins: number;
  scheduledLayoverMins: number;
  totalLayoverMins: number;
  intlCheckinSecurityBufferMins: number;
  liveTransferMins: number;
  bufferedReturnTransferMins: number;
  luggagePickupMins: number;
  totalReturnDeductionMins: number;
  inboundExitMins: number;
  earliestCityArrivalMins: number;
  latestTurnbackMins: number;
  turnbackAlertMins: number;
  turnbackFeasible: boolean;
  earliestCityArrivalClock: string;
  latestTurnbackClock: string | null;
  turnbackAlertClock: string | null;
  netCityWindowMins: number;
  minRequiredCityWindowMins: number;
  canEnterCity: boolean;
  decision: LayoverDecision;
  blockReasons: LayoverBlockReason[];
  visaOutcome: VisaOutcomeCode | 'hkg_sar_independent' | 'nationality_missing';
  recommendedRoute: MicroRoutePlan | null;
  driverCard: BrightFaceDriverCard;
  unbundledItems: UnbundledServiceItem[];
  freeL0Tool: true;
  separateSellersOnly: true;
  combinedPackagePriceProhibited: true;
}

/** Exact integer ceiling for `liveTransferMins * 1.35` (avoids IEEE-754 float drift like ceil(180*1.35)=244). */
export function ceilCongestedTransferMins(liveTransferMins: number): number {
  const safe = Number.isFinite(liveTransferMins) ? Math.round(liveTransferMins) : 42;
  return Math.floor((safe * CONGESTION_NUMERATOR + CONGESTION_DENOMINATOR - 1) / CONGESTION_DENOMINATOR);
}

export function parseClockToMinutes(clock: string): number {
  const m = /^\s*(\d{1,2}):(\d{2})\s*$/.exec(String(clock || ''));
  if (!m) return 8 * 60;
  const h = Math.min(23, Math.max(0, Number(m[1])));
  const min = Math.min(59, Math.max(0, Number(m[2])));
  if (!Number.isFinite(h) || !Number.isFinite(min)) return 8 * 60;
  return h * 60 + min;
}

/** Formats minutes offset from day-0 00:00 as HH:MM with explicit (+Nd) or (-Nd) day markers. */
export function formatMinutesAsClock(totalMins: number): string {
  if (!Number.isFinite(totalMins)) return '--:--';
  const whole = Math.floor(totalMins);
  const dayOffset = Math.floor(whole / 1440);
  const normalized = ((whole % 1440) + 1440) % 1440;
  const h = Math.floor(normalized / 60);
  const m = normalized % 60;
  const base = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  if (dayOffset > 0) return `${base} (+${dayOffset}d)`;
  if (dayOffset < 0) return `${base} (${dayOffset}d)`;
  return base;
}

export function formatDurationHM(mins: number): string {
  if (!Number.isFinite(mins)) return '0m';
  const safe = Math.max(0, Math.floor(mins));
  const h = Math.floor(safe / 60);
  const m = safe % 60;
  if (h === 0) return `${m}m`;
  if (m === 0) return `${h}h`;
  return `${h}h ${m}m`;
}

export function buildBrightFaceDriverCard(hubCode: LayoverHubCode, terminal?: string): BrightFaceDriverCard {
  const hub = LAYOVER_HUBS[hubCode] || LAYOVER_HUBS.PVG;
  const resolvedTerminal = terminal && hub.terminals.includes(terminal) ? terminal : hub.defaultTerminal;
  return {
    greetingZh: LAYOVER_DRIVER_GREETING_ZH,
    mainZh: hub.driverCardMainZh[resolvedTerminal] || hub.driverCardMainZh[hub.defaultTerminal],
    addressZh: hub.driverCardAddressZh[resolvedTerminal] || hub.driverCardAddressZh[hub.defaultTerminal],
    noteZh: LAYOVER_DRIVER_NOTE_ZH,
    closingZh: LAYOVER_DRIVER_CLOSING_ZH,
  };
}

/** [P0-1] L0 free tool: ONLY independent third-party field services (zero fictitious digital SKUs). */
export function buildUnbundledItems(hub: LayoverHubSpec, canEnterCity: boolean): UnbundledServiceItem[] {
  if (canEnterCity) {
    return [
      {
        itemId: 'airport_express_public',
        category: 'public_transit',
        sellerName: hub.expressOperator,
        priceAnchor: hub.expressFareAnchor,
        bundled: false,
      },
      {
        itemId: 'airport_luggage_storage',
        category: 'luggage_storage',
        sellerName: `${hub.code} Airport Baggage Service`,
        priceAnchor: hub.luggageSpots[0].priceAnchor,
        bundled: false,
      },
      {
        itemId: 'esim_24h_short',
        category: 'connectivity',
        sellerName: 'Licensed eSIM Carrier Partner',
        priceAnchor: 'USD 2.99–4.99 (est.)',
        bundled: false,
      },
      {
        itemId: 'private_transfer_optional',
        category: 'private_transfer',
        sellerName: 'Independent Transfer Partner (Mozio / Klook / Trip.com)',
        priceAnchor: 'USD 75–160 (est., 2–4 pax)',
        bundled: false,
      },
    ];
  }
  return [
    {
      itemId: 'airside_lounge_optional',
      category: 'airside_lounge',
      sellerName: hub.airsideOptions[0].sellerName,
      priceAnchor: hub.airsideOptions[0].priceAnchor,
      bundled: false,
    },
    {
      itemId: 'airside_rest_optional',
      category: 'airside_rest',
      sellerName: hub.airsideOptions[1].sellerName,
      priceAnchor: hub.airsideOptions[1].priceAnchor,
      bundled: false,
    },
  ];
}

function clampFiniteInt(value: unknown, fallback: number, min: number, max: number): number {
  const num = Number(value);
  if (!Number.isFinite(num)) return fallback;
  return Math.min(max, Math.max(min, Math.round(num)));
}

export function evaluateLayoverFlash(
  input: LayoverEvalInput,
  rules?: ArrivalRulesData | null,
): LayoverEvalResult {
  const hub = LAYOVER_HUBS[input.hubCode] || LAYOVER_HUBS.PVG;
  const terminal = input.terminal && hub.terminals.includes(input.terminal) ? input.terminal : hub.defaultTerminal;

  const arrivalMins = parseClockToMinutes(input.arrivalClock);
  let nextDepartureMins = parseClockToMinutes(input.nextDepartureClock);
  if (nextDepartureMins <= arrivalMins) {
    nextDepartureMins += 1440;
  }
  const extraDays = clampFiniteInt(input.extraLayoverDays ?? 0, 0, 0, 30);
  nextDepartureMins += extraDays * 1440;

  // [P0-3] Strict finite guard on all numeric inputs (NaN / Infinity can never slip into math!).
  const rawDelay = input.arrivalDelayMins;
  const delayIsFinite = rawDelay === undefined || Number.isFinite(Number(rawDelay));
  const rawTransfer = input.liveTransferMins;
  const transferIsFinite = rawTransfer === undefined || Number.isFinite(Number(rawTransfer));

  const arrivalDelayMins = clampFiniteInt(rawDelay ?? 0, 0, MIN_ARRIVAL_DELAY_MINS, MAX_ARRIVAL_DELAY_MINS);
  const liveTransferMins = clampFiniteInt(
    rawTransfer ?? hub.defaultLiveTransferMins,
    hub.defaultLiveTransferMins,
    MIN_LIVE_TRANSFER_MINS,
    MAX_LIVE_TRANSFER_MINS,
  );

  const effectiveArrivalMins = arrivalMins + arrivalDelayMins;
  const scheduledLayoverMins = Math.max(0, nextDepartureMins - arrivalMins);
  const totalLayoverMins = Math.max(0, nextDepartureMins - effectiveArrivalMins);

  const intlCheckinSecurityBufferMins = DEFAULT_INTL_CHECKIN_SECURITY_BUFFER_MINS;
  const bufferedReturnTransferMins = ceilCongestedTransferMins(liveTransferMins);
  const luggagePickupMins =
    input.usesLuggageStorage || !input.bagsCheckedThrough ? DEFAULT_LUGGAGE_PICKUP_MINS : 0;
  const totalReturnDeductionMins =
    intlCheckinSecurityBufferMins + bufferedReturnTransferMins + luggagePickupMins;

  const latestTurnbackMins = nextDepartureMins - totalReturnDeductionMins;
  const turnbackAlertMins = latestTurnbackMins - TURNBACK_ALERT_LEAD_MINS;
  const turnbackFeasible = latestTurnbackMins > effectiveArrivalMins && delayIsFinite && transferIsFinite;

  const inboundExitMins = input.bagsCheckedThrough
    ? INBOUND_EXIT_CHECKED_THROUGH_MINS
    : INBOUND_EXIT_RECLAIM_BAGS_MINS;
  const earliestCityArrivalMins = effectiveArrivalMins + inboundExitMins + liveTransferMins;
  const netCityWindowMins = turnbackFeasible
    ? Math.max(0, latestTurnbackMins - earliestCityArrivalMins)
    : 0;

  const blockReasons: LayoverBlockReason[] = [];

  if (scheduledLayoverMins > MAX_LAYOVER_MINS || totalLayoverMins > MAX_LAYOVER_MINS) {
    blockReasons.push('layover_exceeds_24h');
  }

  let visaOutcome: VisaOutcomeCode | 'hkg_sar_independent' | 'nationality_missing' = 'hkg_sar_independent';
  if (hub.isMainlandCn) {
    if (input.isRoundtripACnA) {
      blockReasons.push('roundtrip_a_cn_a_ineligible_for_transit');
    }
    const nat = String(input.nationalityCode || '').trim().toUpperCase();
    if (!nat || nat === 'OTHER') {
      visaOutcome = nat === 'OTHER' ? 'check_official' : 'nationality_missing';
      blockReasons.push('nationality_not_verified_fail_closed');
    } else if (rules) {
      const stayDays = Math.max(1, Math.floor(nextDepartureMins / 1440) - Math.floor(arrivalMins / 1440) + 1);
      const visaRes = evaluateVisaEligibility(
        {
          countryCode: nat,
          stayDays,
          onwardToThirdRegion: input.isRoundtripACnA ? 'no' : 'yes',
        },
        rules,
      );
      visaOutcome = visaRes.code;
      const eligibleCodes: VisaOutcomeCode[] = ['visa_free_30d', 'visa_free_30d_plus_transit', 'transit_240h'];
      if (!eligibleCodes.includes(visaRes.code)) {
        blockReasons.push('visa_not_eligible_fail_closed');
      }
    } else {
      visaOutcome = 'check_official';
      blockReasons.push('nationality_not_verified_fail_closed');
    }
  }

  if (netCityWindowMins < MIN_NET_CITY_WINDOW_MINS || !turnbackFeasible) {
    blockReasons.push('net_city_window_below_3_5h');
  }

  const canEnterCity = blockReasons.length === 0;
  let recommendedRoute: MicroRoutePlan | null = null;
  if (canEnterCity) {
    for (const r of hub.microRoutes) {
      if (netCityWindowMins >= r.minNetWindowMins) {
        recommendedRoute = r;
      }
    }
    if (!recommendedRoute) recommendedRoute = hub.microRoutes[0];
  }

  return {
    hub,
    terminal,
    arrivalMins,
    effectiveArrivalMins,
    nextDepartureMins,
    arrivalDelayMins,
    scheduledLayoverMins,
    totalLayoverMins,
    intlCheckinSecurityBufferMins,
    liveTransferMins,
    bufferedReturnTransferMins,
    luggagePickupMins,
    totalReturnDeductionMins,
    inboundExitMins,
    earliestCityArrivalMins,
    latestTurnbackMins,
    turnbackAlertMins,
    turnbackFeasible,
    earliestCityArrivalClock: formatMinutesAsClock(earliestCityArrivalMins),
    latestTurnbackClock: turnbackFeasible ? formatMinutesAsClock(latestTurnbackMins) : null,
    turnbackAlertClock: turnbackFeasible ? formatMinutesAsClock(turnbackAlertMins) : null,
    netCityWindowMins,
    minRequiredCityWindowMins: MIN_NET_CITY_WINDOW_MINS,
    canEnterCity,
    decision: canEnterCity ? 'enter_city_flash' : 'stay_airside_fail_closed',
    blockReasons,
    visaOutcome,
    recommendedRoute,
    driverCard: buildBrightFaceDriverCard(hub.code, terminal),
    unbundledItems: buildUnbundledItems(hub, canEnterCity),
    freeL0Tool: true,
    separateSellersOnly: true,
    combinedPackagePriceProhibited: true,
  };
}
