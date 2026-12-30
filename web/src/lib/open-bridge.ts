// Zero-PII Universal Link & Conversion Bridge (/r/open + <ToolConversionCta.astro>).
// Pure deterministic TypeScript module (zero DOM, zero network, zero raw user-input echo).
//
// Security & compliance invariants:
//   - Accepts ONLY 7 whitelisted zero-PII enum parameters: tool, lang, hub, cc, att, pair, src.
//   - Every returned value is selected from a frozen constant allowlist — NEVER a raw slice of
//     user input — making reflected XSS and arbitrary PII echo mathematically impossible.
//   - Apple 3.1.1 & ADR-0018 separation: App Universal Link handoff (/r/open) is kept physically
//     distinct from independent Web Checkout (/start, /checkout), and official-only venues
//     enforce zero commercial/commission links.

import { SITE_URL, localizedSubpath, type ToolLocaleCode } from '../data/seo.ts';

export const OPEN_BRIDGE_ALLOWED_KEYS = Object.freeze([
  'tool',
  'lang',
  'hub',
  'cc',
  'att',
  'pair',
  'src',
] as const);

export type OpenBridgeParamKey = (typeof OPEN_BRIDGE_ALLOWED_KEYS)[number];

export const OPEN_BRIDGE_LANGS = Object.freeze([
  'en',
  'zh',
  'ja',
  'ko',
  'fr',
  'es',
  'ru',
  'de',
  'ar',
] as const);

export interface OpenBridgeToolSpec {
  readonly id: OpenBridgeToolId;
  readonly path: string;
  readonly localized: boolean;
  readonly labelEn: string;
}

export const OPEN_BRIDGE_TOOLS = Object.freeze({
  'visa-240h': {
    id: 'visa-240h',
    path: '/tools/visa-free-checker',
    localized: true,
    labelEn: '240-Hour Visa-Free Transit Checker',
  },
  'visa-30d': {
    id: 'visa-30d',
    path: '/tools/china-30-day-visa-free-checker',
    localized: true,
    labelEn: '30-Day Visa-Free Eligibility Checker',
  },
  'caac-3c': {
    id: 'caac-3c',
    path: '/tools/china-3c-powerbank-security-checker',
    localized: true,
    labelEn: '3C Power Bank & Security Checker',
  },
  'pay-fee': {
    id: 'pay-fee',
    path: '/tools/alipay-wechat-fee-calculator',
    localized: true,
    labelEn: 'Alipay & WeChat Pay Fee Calculator',
  },
  'rail-12306': {
    id: 'rail-12306',
    path: '/tools/12306-ticket-release-calendar',
    localized: true,
    labelEn: '12306 15-Day Train Release Calendar',
  },
  'tax-refund': {
    id: 'tax-refund',
    path: '/tools/china-tax-refund-calculator',
    localized: true,
    labelEn: '11% Departure Tax Refund Calculator',
  },
  tickets: {
    id: 'tickets',
    path: '/tools/china-ticket-release-calculator',
    localized: true,
    labelEn: 'China Attractions Ticket Drop Calendar',
  },
  'holiday-cal': {
    id: 'holiday-cal',
    path: '/tools/china-holiday-crowd-calendar',
    localized: true,
    labelEn: 'China Public Holidays & Crowd Calendar',
  },
  'accom-24h': {
    id: 'accom-24h',
    path: '/tools/china-24h-accommodation-registration',
    localized: true,
    labelEn: '24-Hour Accommodation Registration Checker',
  },
  'taxi-card': {
    id: 'taxi-card',
    path: '/tools/chinese-taxi-address-card',
    localized: true,
    labelEn: 'Chinese Taxi & Hotel Address Card Builder',
  },
  'allergy-card': {
    id: 'allergy-card',
    path: '/tools/chinese-allergy-halal-card',
    localized: true,
    labelEn: 'Chinese Food Allergy & Halal Card Builder',
  },
  layover: {
    id: 'layover',
    path: '/layover',
    localized: true,
    labelEn: 'Transit Flash 6–24h Layover Planner',
  },
  esim: {
    id: 'esim',
    path: '/tools/china-esim-compatibility-checker',
    localized: true,
    labelEn: 'China eSIM Lock & CH/A Checker',
  },
  'esim-fallback': {
    id: 'esim-fallback',
    path: '/tools/china-esim-compatibility-checker',
    localized: true,
    labelEn: 'China eSIM & Physical SIM Fallback Guide',
  },
  'train-flight': {
    id: 'train-flight',
    path: '/tools/china-train-vs-flight',
    localized: true,
    labelEn: 'High-Speed Train vs Flight Estimator',
  },
  'china-sim': {
    id: 'china-sim',
    path: '/sim',
    localized: true,
    labelEn: 'China Sim 5-Minute Survival Sandbox',
  },
  care: {
    id: 'care',
    path: '/care',
    localized: true,
    labelEn: 'China Care Hospital Admin Bridge',
  },
  tools: {
    id: 'tools',
    path: '/tools',
    localized: true,
    labelEn: 'Free China Travel Micro-Tools',
  },
  datasets: {
    id: 'datasets',
    path: '/datasets',
    localized: false,
    labelEn: 'Go2China Open Verified Datasets',
  },
} as const);

export type OpenBridgeToolId = keyof typeof OPEN_BRIDGE_TOOLS;

export const OPEN_BRIDGE_HUBS = Object.freeze({
  PVG: 'Shanghai Pudong (PVG)',
  PKX: 'Beijing Daxing (PKX)',
  PEK: 'Beijing Capital (PEK)',
  CAN: 'Guangzhou Baiyun (CAN)',
  TFU: 'Chengdu Tianfu (TFU)',
  HKG: 'Hong Kong Intl (HKG)',
  XIY: "Xi'an Xianyang (XIY)",
  CKG: 'Chongqing Jiangbei (CKG)',
  HGH: 'Hangzhou Xiaoshan (HGH)',
  SZX: "Shenzhen Bao'an (SZX)",
} as const);

export type OpenBridgeHubCode = keyof typeof OPEN_BRIDGE_HUBS;

// Frozen ISO 3166-1 alpha-2 country/region allowlist (prevents echoing arbitrary 2-letter tokens).
const ISO_3166_ALPHA2_CODES =
  'AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ ' +
  'CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR ' +
  'GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP ' +
  'KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ ' +
  'NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW ' +
  'SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ ' +
  'UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW';

const ISO_CC_MAP: ReadonlyMap<string, string> = new Map(
  ISO_3166_ALPHA2_CODES.split(' ').map((code) => [code, code]),
);

export interface OpenBridgeAttractionSpec {
  readonly id: string;
  readonly labelEn: string;
  readonly officialOnly: boolean;
}

const RAW_ATTRACTIONS: ReadonlyArray<readonly [string, string, boolean]> = [
  ['beijing.palace-museum', 'The Palace Museum', true],
  ['beijing.national-museum', 'National Museum of China', true],
  ['beijing.mao-mausoleum', 'Chairman Mao Memorial Hall', true],
  ['beijing.tiananmen-rostrum', "Tian'anmen Rostrum", true],
  ['beijing.tiananmen-square', "Tian'anmen Square", true],
  ['beijing.prince-gong-mansion', "Prince Gong's Mansion", true],
  ['beijing.mutianyu', 'Mutianyu Great Wall', false],
  ['beijing.badaling', 'Badaling Great Wall', false],
  ['xian.qin-mausoleum-museum', 'Terracotta Warriors Museum', false],
  ['xian.shaanxi-history-museum', 'Shaanxi History Museum', true],
  ['xian.beilin-museum', "Xi'an Beilin Museum", true],
  ['chengdu.panda-base', 'Chengdu Giant Panda Base', false],
  ['chengdu.museum', 'Chengdu Museum', true],
  ['shanghai.museum-peoples-square', "Shanghai Museum (People's Square)", false],
  ['shanghai.museum-east', 'Shanghai Museum East', true],
  ['suzhou.suzhou-museum-main', 'Suzhou Museum (Main Branch)', true],
  ['suzhou.humble-administrators-garden', "Humble Administrator's Garden", false],
  ['suzhou.zhuozheng-wenya-night', 'Zhuozheng Wenya Night Tour', false],
  ['deyang.sanxingdui-museum', 'Sanxingdui Museum', true],
  ['nanjing.nanjing-museum', 'Nanjing Museum', true],
  ['nanjing.sun-yat-sen-mausoleum', 'Sun Yat-sen Mausoleum', true],
  ['nanjing.nanjing-massacre-memorial', 'Nanjing Massacre Memorial Hall', true],
  ['xiamen.gulangyu-ferry', 'Gulangyu Official Ferry', true],
  ['xiamen.xiamen-university', 'Xiamen University (Siming)', true],
  ['hangzhou.lingyin-feilaifeng', 'Lingyin Temple & Feilai Peak', true],
  ['hangzhou.liangzhu-archaeological-ruins', 'Liangzhu Archaeological Ruins', true],
  ['hangzhou.zhejiang-provincial-museum', 'Zhejiang Provincial Museum', true],
  ['wuhan.yellow-crane-tower', 'Yellow Crane Tower', false],
  ['wuhan.hubei-provincial-museum', 'Hubei Provincial Museum', true],
  ['zhangjiajie.national-forest-park', 'Zhangjiajie National Forest Park', false],
  ['changsha.hunan-museum', 'Hunan Museum', true],
  ['jiuzhaigou.scenic-area', 'Jiuzhaigou Valley Scenic Area', false],
  ['dunhuang.mogao-caves', 'Mogao Caves (Dunhuang)', true],
  ['lhasa.potala-palace', 'Potala Palace', true],
  ['harbin.ice-and-snow-world', 'Harbin Ice and Snow World', false],
  ['beijing.summer-palace', 'Summer Palace', false],
  ['beijing.temple-of-heaven', 'Temple of Heaven Park', false],
  ['beijing.lama-temple', 'Lama Temple (Yonghegong)', true],
  ['shanghai.astronomy-museum', 'Shanghai Astronomy Museum', true],
  ['shanghai.disney-resort', 'Shanghai Disney Resort', false],
  ['guangzhou.guangdong-museum', 'Guangdong Museum', true],
  ['zhengzhou.henan-museum', 'Henan Museum', true],
  ['huangshan.scenic-area', 'Mount Huangshan Scenic Area', false],
  ['lijiang.jade-dragon-snow-mountain-cableway', 'Jade Dragon Snow Mountain Cableway', true],
  ['guilin.li-river-cruise', 'Li River Official Scenic Cruise', false],
  ['qingdao.laoshan-scenic-area', 'Laoshan Scenic Area', false],
  ['chongqing.three-gorges-museum', 'Three Gorges Museum', true],
  ['chongqing.dazu-rock-carvings', 'Dazu Rock Carvings', false],
  ['chengdu.dujiangyan-irrigation-system', 'Dujiangyan Irrigation System', false],
];

const ATTRACTION_BY_KEY: ReadonlyMap<string, OpenBridgeAttractionSpec> = (() => {
  const m = new Map<string, OpenBridgeAttractionSpec>();
  for (const [id, labelEn, officialOnly] of RAW_ATTRACTIONS) {
    const spec: OpenBridgeAttractionSpec = Object.freeze({ id, labelEn, officialOnly });
    m.set(id, spec);
    m.set(id.replace(/\./g, '-'), spec);
  }
  return m;
})();

export const OPEN_BRIDGE_PAIRS = Object.freeze({
  'shanghai-beijing': 'Shanghai ↔ Beijing',
  'beijing-xian': "Beijing ↔ Xi'an",
  'shanghai-hangzhou': 'Shanghai ↔ Hangzhou',
  'shanghai-suzhou': 'Shanghai ↔ Suzhou',
  'shanghai-nanjing': 'Shanghai ↔ Nanjing',
  'chengdu-chongqing': 'Chengdu ↔ Chongqing',
  'guangzhou-shenzhen': 'Guangzhou ↔ Shenzhen',
  'guangzhou-hong-kong': 'Guangzhou ↔ Hong Kong',
  'beijing-nanjing': 'Beijing ↔ Nanjing',
  'guangzhou-guilin': 'Guangzhou ↔ Guilin',
  'xiamen-shenzhen': 'Xiamen ↔ Shenzhen',
  'beijing-qingdao': 'Beijing ↔ Qingdao',
  'chengdu-kunming': 'Chengdu ↔ Kunming',
  'hangzhou-nanjing': 'Hangzhou ↔ Nanjing',
  'chongqing-xian': "Chongqing ↔ Xi'an",
  'shanghai-zhangjiajie': 'Shanghai ↔ Zhangjiajie',
  'chengdu-jiuzhaigou': 'Chengdu ↔ Jiuzhaigou',
  'beijing-datong': 'Beijing ↔ Datong',
  'beijing-pingyao': 'Beijing ↔ Pingyao',
  'hangzhou-huangshan': 'Hangzhou ↔ Huangshan',
  'guangzhou-xiamen': 'Guangzhou ↔ Xiamen',
  'shenzhen-guilin': 'Shenzhen ↔ Guilin',
  'shanghai-wuhan': 'Shanghai ↔ Wuhan',
  'xian-chengdu': "Xi'an ↔ Chengdu",
  'beijing-harbin': 'Beijing ↔ Harbin',
  'shanghai-yiwu': 'Shanghai ↔ Yiwu',
  'hong-kong-shenzhen': 'Hong Kong ↔ Shenzhen',
  'hong-kong-xiamen': 'Hong Kong ↔ Xiamen',
  'hong-kong-shanghai': 'Hong Kong ↔ Shanghai',
  'beijing-chengdu': 'Beijing ↔ Chengdu',
  'shanghai-chengdu': 'Shanghai ↔ Chengdu',
  'shanghai-xian': "Shanghai ↔ Xi'an",
  'beijing-hangzhou': 'Beijing ↔ Hangzhou',
  'shanghai-guangzhou': 'Shanghai ↔ Guangzhou',
  'beijing-guangzhou': 'Beijing ↔ Guangzhou',
} as const);

export type OpenBridgePairId = keyof typeof OPEN_BRIDGE_PAIRS;

export const OPEN_BRIDGE_SOURCES = Object.freeze([
  'tool_cta',
  'tools_index',
  'dataset',
  'dataset_china-visa-free-240h-65-ports-2026',
  'dataset_china-top-49-attractions-foreign-passport-booking',
  'dataset_china-foreign-card-payment-tax-refund-2026',
  'dataset_china-caac-3c-powerbank-rail-12306-security-2026',
  'dataset_china-public-holidays-24h-registration-2026-2027',
  'dataset_china-100-cities-bilingual-places-directory',
  'dataset_domains',
  'guide_cta',
  'city_page',
  'ticket_page',
  'compare_page',
  'home_cta',
  'layover_cta',
  'sim_cta',
  'care_cta',
  'qr_card',
] as const);

export type OpenBridgeSourceId = (typeof OPEN_BRIDGE_SOURCES)[number];

const LANG_MAP: ReadonlyMap<string, ToolLocaleCode> = new Map(
  OPEN_BRIDGE_LANGS.map((l) => [l, l]),
);
const TOOL_MAP: ReadonlyMap<string, OpenBridgeToolId> = new Map(
  (Object.keys(OPEN_BRIDGE_TOOLS) as OpenBridgeToolId[]).map((k) => [k, k]),
);
const HUB_MAP: ReadonlyMap<string, OpenBridgeHubCode> = new Map(
  (Object.keys(OPEN_BRIDGE_HUBS) as OpenBridgeHubCode[]).map((k) => [k, k]),
);
const PAIR_MAP: ReadonlyMap<string, OpenBridgePairId> = new Map(
  (Object.keys(OPEN_BRIDGE_PAIRS) as OpenBridgePairId[]).map((k) => [k, k]),
);
const SRC_MAP: ReadonlyMap<string, OpenBridgeSourceId> = new Map(
  OPEN_BRIDGE_SOURCES.map((s) => [s, s]),
);

export interface OpenBridgeInput {
  tool?: string | null;
  lang?: string | null;
  hub?: string | null;
  cc?: string | null;
  att?: string | null;
  pair?: string | null;
  src?: string | null;
}

export interface ParsedOpenBridge {
  readonly tool: OpenBridgeToolId | null;
  readonly lang: ToolLocaleCode;
  readonly hub: OpenBridgeHubCode | null;
  readonly cc: string | null;
  readonly att: string | null;
  readonly pair: OpenBridgePairId | null;
  readonly src: OpenBridgeSourceId | null;
  readonly droppedUnknownKeys: number;
  readonly droppedInvalidValues: number;
}

function normalizeToken(raw: string | null | undefined, maxLen = 64): string {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > maxLen) return '';
  return trimmed;
}

export function parseOpenBridgeParams(
  input: string | URLSearchParams | OpenBridgeInput | null | undefined,
): ParsedOpenBridge {
  const entries: Array<[string, string]> = [];
  if (typeof input === 'string') {
    const query = input.startsWith('?') ? input.slice(1) : input;
    const usp = new URLSearchParams(query);
    usp.forEach((v, k) => entries.push([k, v]));
  } else if (typeof URLSearchParams !== 'undefined' && input instanceof URLSearchParams) {
    input.forEach((v, k) => entries.push([k, v]));
  } else if (input && typeof input === 'object') {
    for (const [k, v] of Object.entries(input)) {
      if (typeof v === 'string') entries.push([k, v]);
    }
  }

  let tool: OpenBridgeToolId | null = null;
  let lang: ToolLocaleCode = 'en';
  let hub: OpenBridgeHubCode | null = null;
  let cc: string | null = null;
  let att: string | null = null;
  let pair: OpenBridgePairId | null = null;
  let src: OpenBridgeSourceId | null = null;
  let droppedUnknownKeys = 0;
  let droppedInvalidValues = 0;

  for (const [rawKey, rawVal] of entries) {
    const key = rawKey.trim().toLowerCase();
    const val = normalizeToken(rawVal);
    switch (key) {
      case 'tool': {
        const hit = TOOL_MAP.get(val.toLowerCase());
        if (hit) tool = hit;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      case 'lang': {
        const hit = LANG_MAP.get(val.toLowerCase());
        if (hit) lang = hit;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      case 'hub': {
        const hit = HUB_MAP.get(val.toUpperCase());
        if (hit) hub = hit;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      case 'cc': {
        const hit = ISO_CC_MAP.get(val.toUpperCase());
        if (hit) cc = hit;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      case 'att': {
        const hit = ATTRACTION_BY_KEY.get(val.toLowerCase());
        if (hit) att = hit.id;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      case 'pair': {
        const hit = PAIR_MAP.get(val.toLowerCase());
        if (hit) pair = hit;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      case 'src': {
        const hit = SRC_MAP.get(val.toLowerCase());
        if (hit) src = hit;
        else if (rawVal !== '') droppedInvalidValues += 1;
        break;
      }
      default: {
        droppedUnknownKeys += 1;
        break;
      }
    }
  }

  return Object.freeze({
    tool,
    lang,
    hub,
    cc,
    att,
    pair,
    src,
    droppedUnknownKeys,
    droppedInvalidValues,
  });
}

export function buildOpenBridgePath(params: OpenBridgeInput = {}): string {
  const parsed = parseOpenBridgeParams(params);
  const qs = new URLSearchParams();
  if (parsed.tool) qs.set('tool', parsed.tool);
  if (parsed.lang !== 'en') qs.set('lang', parsed.lang);
  if (parsed.hub) qs.set('hub', parsed.hub);
  if (parsed.cc) qs.set('cc', parsed.cc);
  if (parsed.att) qs.set('att', parsed.att);
  if (parsed.pair) qs.set('pair', parsed.pair);
  if (parsed.src) qs.set('src', parsed.src);
  const encoded = qs.toString();
  return encoded ? `/r/open?${encoded}` : '/r/open';
}

export function buildOpenBridgeUniversalUrl(params: OpenBridgeInput = {}): string {
  return `${SITE_URL}${buildOpenBridgePath(params)}`;
}

export function resolveReturnToolPath(parsed: ParsedOpenBridge): string {
  const spec = parsed.tool ? OPEN_BRIDGE_TOOLS[parsed.tool] : OPEN_BRIDGE_TOOLS.tools;
  const basePath = spec.localized ? localizedSubpath(parsed.lang, spec.path) : spec.path;
  const qs = new URLSearchParams();
  if (spec.id === 'tickets' && parsed.att) {
    qs.set('attraction', parsed.att);
  }
  if (spec.id === 'train-flight' && parsed.pair) {
    qs.set('pair', parsed.pair);
  }
  const suffix = qs.toString();
  return suffix ? `${basePath}?${suffix}` : basePath;
}

export function isOfficialOnlyAttractionId(attId: string | null | undefined): boolean {
  if (!attId) return false;
  return ATTRACTION_BY_KEY.get(attId.trim().toLowerCase())?.officialOnly === true;
}

/**
 * Strictly allows single-slash same-origin relative paths only, rejecting protocol-relative
 * (`//evil.com`), backslash (`/\evil.com`), scheme (`javascript:`), whitespace, and control chars.
 */
export function sanitizeCompanionHref(raw: unknown): string | null {
  const trimmed = typeof raw === 'string' ? raw.trim() : '';
  return /^\/(?![/\\])[^\s\u0000-\u001f]*$/.test(trimmed) ? trimmed : null;
}

export interface OpenBridgeContextChip {
  readonly key: 'tool' | 'hub' | 'cc' | 'att' | 'pair';
  readonly value: string;
}

/**
 * Produces strictly curated, frozen constant display chips for /r/open.
 * Never returns any raw substring from untrusted query parameters.
 */
export function describeOpenBridgeContext(parsed: ParsedOpenBridge): OpenBridgeContextChip[] {
  const chips: OpenBridgeContextChip[] = [];
  if (parsed.tool) {
    chips.push({ key: 'tool', value: OPEN_BRIDGE_TOOLS[parsed.tool].labelEn });
  }
  if (parsed.hub) {
    chips.push({ key: 'hub', value: OPEN_BRIDGE_HUBS[parsed.hub] });
  }
  if (parsed.cc) {
    chips.push({ key: 'cc', value: parsed.cc });
  }
  if (parsed.att) {
    const spec = ATTRACTION_BY_KEY.get(parsed.att);
    if (spec) chips.push({ key: 'att', value: spec.labelEn });
  }
  if (parsed.pair) {
    chips.push({ key: 'pair', value: OPEN_BRIDGE_PAIRS[parsed.pair] });
  }
  return chips;
}

export interface ToolConversionCtaCopy {
  readonly eyebrow: string;
  readonly heading: string;
  readonly description: string;
  readonly appLaneTitle: string;
  readonly appLaneDesc: string;
  readonly appBtnLabel: string;
  readonly webLaneTitle: string;
  readonly webLaneDesc: string;
  readonly startBtnLabel: string;
  readonly checkoutBtnLabel: string;
  readonly companionBtnDefault: string;
  readonly officialOnlyBadge: string;
  readonly officialOnlyDesc: string;
  readonly complianceFootnote: string;
}

export const TOOL_CONVERSION_CTA_COPY: Readonly<Record<ToolLocaleCode, ToolConversionCtaCopy>> = Object.freeze({
  en: {
    eyebrow: 'Take it offline · Zero PII',
    heading: 'Save this result in Go2China or prep before you land',
    description:
      'Use the free iOS App handoff for offline reminders and pure Chinese Show Cards, or prepare your trip on the web with transparent, non-renewing passes.',
    appLaneTitle: 'Go2China iOS App (Free Offline Handoff)',
    appLaneDesc:
      'Opens directly in the Go2China iOS App via Universal Link with zero personal data passed.',
    appBtnLabel: 'Open in Go2China App',
    webLaneTitle: 'Web-Only Pre-Trip Pack (Apple 3.1.1 Isolated)',
    webLaneDesc:
      'China Ready Starter Pack ($34.99 transparent split: 15-day 10GB China roaming eSIM + 14-day Explorer Pass, zero auto-renewal).',
    startBtnLabel: 'View Starter Pack ($34.99 · Web)',
    checkoutBtnLabel: 'Continue to Web Checkout',
    companionBtnDefault: 'Open interactive web tool',
    officialOnlyBadge: 'Official Only · Zero Commission (ADR-0018)',
    officialOnlyDesc:
      'This attraction is official-channel only. Go2China takes zero commission and never sells or resells official-only tickets — book directly on the official portal above or set a free offline alert in the app.',
    complianceFootnote:
      'App Universal Link handoff carries zero PII. Web Starter Pack & Trip Pass checkout stays strictly in your browser with transparent accounting and zero auto-renewal.',
  },
  zh: {
    eyebrow: '离线随身带 · 零个人隐私传输',
    heading: '把工具结果带进 Go2China App，或行前一站配齐',
    description:
      '通过免费 iOS App 通用链接离线保存提醒与中文亮屏出示卡，或在网页端透明选配不自动续费的行前通行证。',
    appLaneTitle: 'Go2China iOS App（免费离线接力）',
    appLaneDesc: '已安装 iOS App 将通过通用链接直接打开，全程仅传零 PII 工具类型参数。',
    appBtnLabel: '在 Go2China App 中打开',
    webLaneTitle: '独立网页行前包（仅网页端结账）',
    webLaneDesc:
      '入境中国行前包（$34.99 透明分账：15 天 10GB 漫游 eSIM + 14 天探索通行证，不自动续费）。',
    startBtnLabel: '查看行前包（$34.99 · 网页）',
    checkoutBtnLabel: '前往网页结账',
    companionBtnDefault: '打开在线交互工具',
    officialOnlyBadge: '官方独家渠道 · 零返佣（ADR-0018）',
    officialOnlyDesc:
      '该场馆仅支持官方渠道预约。Go2China 严格遵守零返佣原则，不代抢、不转售官方独家门票；请直接通过上方官方入口预约，或在 App 内设置免费离线提醒。',
    complianceFootnote:
      'App 通用链接不传输任何个人身份信息；网页端行前包与通行证独立于浏览器完成透明结算，零自动续费。',
  },
  ja: {
    eyebrow: 'オフライン保存 · PII ゼロ',
    heading: '結果を Go2China アプリで保存、または渡航前セットを準備',
    description:
      '無料の iOS アプリ連携でオフライン通知や中国語提示カードを活用するか、自動更新なしの Web 限定スターターパックで事前準備できます。',
    appLaneTitle: 'Go2China iOS アプリ（無料オフライン連携）',
    appLaneDesc: 'Universal Link でアプリを直接起動します。個人情報は一切送信されません。',
    appBtnLabel: 'Go2China アプリで開く',
    webLaneTitle: 'Web 限定 渡航前パック（ブラウザ決済）',
    webLaneDesc:
      'China Ready Starter Pack（$34.99 明朗内訳：15日間 10GB ローミング eSIM + 14日間パス、自動更新なし）。',
    startBtnLabel: 'スターターパックを見る（$34.99 · Web）',
    checkoutBtnLabel: 'Web 決済へ進む',
    companionBtnDefault: '無料ツールを開く',
    officialOnlyBadge: '公式専用窓口 · 手数料ゼロ（ADR-0018）',
    officialOnlyDesc:
      'この施設は公式予約専用です。Go2China は紹介手数料を一切受け取らず、転売や代行も行いません。上記の公式窓口から直接ご予約ください。',
    complianceFootnote:
      'アプリの Universal Link は個人情報を送信しません。Web 決済はブラウザ内で独立完結し、自動更新は一切ありません。',
  },
  ko: {
    eyebrow: '오프라인 저장 · 개인정보 미전송',
    heading: 'Go2China 앱에서 오프라인으로 저장하거나 출발 전 준비하기',
    description:
      '무료 iOS 앱 연동으로 오프라인 알림과 중국어 제시 카드를 사용하거나, 자동 갱신 없는 웹 전용 스타터 팩으로 미리 준비하세요.',
    appLaneTitle: 'Go2China iOS 앱 (무료 오프라인 연동)',
    appLaneDesc: 'Universal Link로 앱을 바로 열며 개인정보는 일절 전달되지 않습니다.',
    appBtnLabel: 'Go2China 앱에서 열기',
    webLaneTitle: '웹 전용 출발 준비 팩 (브라우저 결제)',
    webLaneDesc:
      'China Ready Starter Pack ($34.99 투명 분할: 15일 10GB 로밍 eSIM + 14일 패스, 자동 갱신 없음).',
    startBtnLabel: '스타터 팩 보기 ($34.99 · 웹)',
    checkoutBtnLabel: '웹 결제로 이동',
    companionBtnDefault: '무료 웹 도구 열기',
    officialOnlyBadge: '공식 전용 예약 · 수수료 0% (ADR-0018)',
    officialOnlyDesc:
      '이 명소는 공식 채널 전용 예약 대상입니다. Go2China는 제휴 수수료를 받지 않으며 티켓 대행이나 재판매를 하지 않습니다. 위 공식 링크에서 직접 예약하세요.',
    complianceFootnote:
      '앱 Universal Link는 개인정보를 전송하지 않습니다. 웹 결제는 브라우저에서 독립 처리되며 자동 갱신이 없습니다.',
  },
  fr: {
    eyebrow: 'Accès hors ligne · Zéro PII',
    heading: 'Enregistrer dans l’app Go2China ou préparer votre arrivée',
    description:
      'Utilisez le lien universel gratuit vers l’app iOS pour vos rappels hors ligne et cartes en chinois, ou préparez votre voyage sur le web sans renouvellement automatique.',
    appLaneTitle: 'App iOS Go2China (transfert hors ligne gratuit)',
    appLaneDesc: 'Ouvre directement l’app iOS via Universal Link sans transmettre de données personnelles.',
    appBtnLabel: 'Ouvrir dans l’app Go2China',
    webLaneTitle: 'Pack départ web uniquement (paiement navigateur)',
    webLaneDesc:
      'China Ready Starter Pack ($34.99 détaillé : eSIM itinérance Chine 15 j / 10 Go + Pass 14 j, sans renouvellement auto).',
    startBtnLabel: 'Voir le Starter Pack ($34.99 · Web)',
    checkoutBtnLabel: 'Accéder au paiement web',
    companionBtnDefault: 'Ouvrir l’outil web gratuit',
    officialOnlyBadge: 'Canal officiel uniquement · Zéro commission (ADR-0018)',
    officialOnlyDesc:
      'Ce site se réserve exclusivement via son portail officiel. Go2China ne perçoit aucune commission et ne revend aucun billet officiel — réservez directement sur le lien officiel ci-dessus.',
    complianceFootnote:
      'Le lien universel de l’app ne transmet aucune donnée personnelle. Le paiement web reste strictement dans le navigateur, sans abonnement automatique.',
  },
  es: {
    eyebrow: 'Uso sin conexión · Cero PII',
    heading: 'Guarda esto en la app Go2China o prepara tu llegada en la web',
    description:
      'Abre el enlace universal gratuito en la app iOS para recordatorios sin conexión y tarjetas en chino, o elige un pase web transparente sin renovación automática.',
    appLaneTitle: 'App iOS Go2China (enlace gratuito sin conexión)',
    appLaneDesc: 'Se abre directo en la app iOS por Universal Link sin enviar datos personales.',
    appBtnLabel: 'Abrir en la app Go2China',
    webLaneTitle: 'Pack previo solo en web (pago en navegador)',
    webLaneDesc:
      'China Ready Starter Pack ($34.99 desglosado: eSIM roaming China 15 días / 10 GB + Pase 14 días, sin renovación automática).',
    startBtnLabel: 'Ver Starter Pack ($34.99 · Web)',
    checkoutBtnLabel: 'Ir al pago web',
    companionBtnDefault: 'Abrir herramienta web gratuita',
    officialOnlyBadge: 'Solo canal oficial · Cero comisión (ADR-0018)',
    officialOnlyDesc:
      'Esta atracción solo acepta reserva en su canal oficial. Go2China cobra cero comisión y nunca revende entradas oficiales — reserva directamente en el enlace oficial arriba.',
    complianceFootnote:
      'El enlace universal a la app no envía datos personales. El pago web se realiza de forma independiente en el navegador y sin renovación automática.',
  },
  ru: {
    eyebrow: 'Офлайн-доступ · Без передачи ПДн',
    heading: 'Сохраните в приложении Go2China или подготовьтесь на сайте',
    description:
      'Откройте бесплатную универсальную ссылку в iOS-приложении для офлайн-напоминаний и карточек на китайском или оформите веб-пакет без автопродления.',
    appLaneTitle: 'Приложение Go2China для iOS (бесплатно офлайн)',
    appLaneDesc: 'Открывается напрямую через Universal Link без передачи персональных данных.',
    appBtnLabel: 'Открыть в Go2China',
    webLaneTitle: 'Веб-пакет перед поездкой (оплата только в браузере)',
    webLaneDesc:
      'China Ready Starter Pack ($34.99 с прозрачной разбивкой: eSIM роуминг Китай 15 дн. / 10 ГБ + пропуск 14 дн., без автопродления).',
    startBtnLabel: 'Смотреть Starter Pack ($34.99 · Веб)',
    checkoutBtnLabel: 'Перейти к веб-оплате',
    companionBtnDefault: 'Открыть бесплатный веб-инструмент',
    officialOnlyBadge: 'Только официальный канал · 0% комиссии (ADR-0018)',
    officialOnlyDesc:
      'Билеты на этот объект оформляются только на официальном портале. Go2China не берёт комиссию и не перепродаёт билеты — бронируйте напрямую по официальной ссылке выше.',
    complianceFootnote:
      'Универсальная ссылка в приложение не передаёт ПДн. Веб-оплата проходит отдельно в браузере с прозрачным учётом и без автопродления.',
  },
  de: {
    eyebrow: 'Offline nutzen · Ohne PII',
    heading: 'In der Go2China App sichern oder online vor der Abreise vorbereiten',
    description:
      'Nutzen Sie den kostenlosen iOS-Universal-Link für Offline-Erinnerungen und chinesische Zeigekarten oder wählen Sie im Web transparente Pässe ohne Abo-Verlängerung.',
    appLaneTitle: 'Go2China iOS App (kostenlose Offline-Übergabe)',
    appLaneDesc: 'Öffnet direkt in der Go2China iOS App per Universal Link – ganz ohne personenbezogene Daten.',
    appBtnLabel: 'In der Go2China App öffnen',
    webLaneTitle: 'Reines Web-Startpaket (nur Browser-Checkout)',
    webLaneDesc:
      'China Ready Starter Pack ($34.99 transparent aufgeteilt: 15 Tage 10 GB China-Roaming-eSIM + 14-Tage-Pass, keine automatische Verlängerung).',
    startBtnLabel: 'Starter Pack ansehen ($34.99 · Web)',
    checkoutBtnLabel: 'Zum Web-Checkout',
    companionBtnDefault: 'Kostenloses Web-Tool öffnen',
    officialOnlyBadge: 'Nur offizieller Kanal · Keine Provision (ADR-0018)',
    officialOnlyDesc:
      'Diese Sehenswürdigkeit ist ausschließlich über den offiziellen Kanal buchbar. Go2China erhält keine Provision und verkauft keine offiziellen Tickets weiter – buchen Sie direkt über den offiziellen Link oben.',
    complianceFootnote:
      'Der App-Universal-Link überträgt keinerlei PII. Der Web-Checkout erfolgt strikt getrennt im Browser ohne automatische Verlängerung.',
  },
  ar: {
    eyebrow: 'حفظ دون إنترنت · دون بيانات شخصية',
    heading: 'احفظ النتيجة في تطبيق Go2China أو جهّز رحلتك عبر الويب',
    description:
      'افتح الرابط الشامل المجاني في تطبيق iOS للتنبيهات وبطاقات العرض الصينية دون إنترنت، أو جهّز رحلتك عبر الويب بباقات شفافة دون تجديد تلقائي.',
    appLaneTitle: 'تطبيق Go2China لنظام iOS (انتقال مجاني دون إنترنت)',
    appLaneDesc: 'يفتح مباشرة في تطبيق iOS عبر الرابط الشامل دون إرسال أي بيانات شخصية.',
    appBtnLabel: 'فتح في تطبيق Go2China',
    webLaneTitle: 'باقة ما قبل السفر عبر الويب فقط (دفع مستقل)',
    webLaneDesc:
      'باقة البداية ($34.99 بتفصيل شفاف: شريحة eSIM تجوال 15 يوماً / 10 جيجابايت + بطاقة 14 يوماً، دون تجديد تلقائي).',
    startBtnLabel: 'عرض باقة البداية ($34.99 · الويب)',
    checkoutBtnLabel: 'المتابعة إلى دفع الويب',
    companionBtnDefault: 'فتح الأداة المجانية على الويب',
    officialOnlyBadge: 'قناة رسمية فقط · عمولة صفر (ADR-0018)',
    officialOnlyDesc:
      'هذا المعلم متاح للحجز عبر القناة الرسمية فقط. لا تتقاضى Go2China أي عمولة ولا تعيد بيع التذاكر الرسمية — احجز مباشرة عبر الرابط الرسمي أعلاه.',
    complianceFootnote:
      'الرابط الشامل للتطبيق لا ينقل أي بيانات شخصية، ويبقى دفع الويب مستقلاً بالكامل داخل المتصفح دون تجديد تلقائي.',
  },
});

export interface OpenBridgePageCopy {
  readonly kicker: string;
  readonly heading: string;
  readonly lead: string;
  readonly contextLabel: string;
  readonly appStoreBtn: string;
  readonly returnToolBtn: string;
  readonly startBtn: string;
  readonly qrHeading: string;
  readonly qrCaption: string;
  readonly officialOnlyBanner: string;
  readonly privacyNote: string;
}

export const OPEN_BRIDGE_COPY: Readonly<Record<ToolLocaleCode, OpenBridgePageCopy>> = Object.freeze({
  en: {
    kicker: 'GO2CHINA · ZERO-PII UNIVERSAL LINK BRIDGE',
    heading: 'Open in the Go2China iOS App',
    lead: 'If Go2China is installed on your iPhone, this Universal Link opens directly in the app. On desktop or without the app installed, scan the QR code below, return to the free browser tool, or explore the web-only Starter Pack.',
    contextLabel: 'Verified tool context (zero PII):',
    appStoreBtn: 'Download Go2China on the App Store',
    returnToolBtn: 'Return to free web tool',
    startBtn: 'China Ready Starter Pack ($34.99 · Web)',
    qrHeading: 'On desktop? Scan with iPhone Camera',
    qrCaption: 'Encodes only whitelisted zero-PII route enums on go2china.space.',
    officialOnlyBanner:
      'ADR-0018 Official-Only Venue: Go2China earns zero commission on this attraction. Book directly through its official portal.',
    privacyNote:
      'Zero PII, zero trackers, zero raw query echo. App handoff and independent web checkout are strictly separated.',
  },
  zh: {
    kicker: 'GO2CHINA · 零 PII 通用链接中转页',
    heading: '在 Go2China iOS App 中打开',
    lead: '如果您的 iPhone 已安装 Go2China App，此通用链接将直接唤起 App。如在电脑端或尚未安装，请扫描下方二维码、返回免费网页工具，或查看独立网页行前包。',
    contextLabel: '已核验工具上下文（零个人隐私）：',
    appStoreBtn: '前往 App Store 下载 Go2China',
    returnToolBtn: '返回对应免费网页工具',
    startBtn: '查看入境行前包（$34.99 · 网页）',
    qrHeading: '当前在电脑端？用 iPhone 相机扫码打开',
    qrCaption: '二维码仅编码 go2china.space 白名单枚举参数，绝不含个人隐私。',
    officialOnlyBanner:
      'ADR-0018 官方独家场馆提示：Go2China 对该场馆零返佣，请直接通过官方渠道预约。',
    privacyNote: '零 PII、零第三方追踪、绝不回显任意用户输入。App 接力与独立网页结账严格区隔。',
  },
  ja: {
    kicker: 'GO2CHINA · ゼロ PII Universal Link ブリッジ',
    heading: 'Go2China iOS アプリで開く',
    lead: 'iPhone に Go2China がインストールされている場合、このままアプリが開きます。PC または未インストールの場合は QR コードを読み取るか、無料 Web ツールへお戻りください。',
    contextLabel: '検証済みツール情報（PII ゼロ）：',
    appStoreBtn: 'App Store で Go2China を入手',
    returnToolBtn: '無料 Web ツールに戻る',
    startBtn: 'China Ready Starter Pack（$34.99 · Web）',
    qrHeading: 'PC から閲覧中ですか？ iPhone カメラで読み取り',
    qrCaption: '許可済みの匿名パラメータのみを QR コード化しています。',
    officialOnlyBanner:
      'ADR-0018 公式専用施設：Go2China は紹介手数料を受け取りません。公式窓口から直接ご予約ください。',
    privacyNote: '個人情報ゼロ・外部トラッカーゼロ・任意入力の反映なし。アプリ連携と Web 決済は独立しています。',
  },
  ko: {
    kicker: 'GO2CHINA · 제로 PII Universal Link 브리지',
    heading: 'Go2China iOS 앱에서 열기',
    lead: 'iPhone에 Go2China 앱이 설치되어 있다면 이 Universal Link가 바로 앱에서 열립니다. PC이거나 앱이 없다면 아래 QR을 스캔하거나 무료 웹 도구로 돌아가세요.',
    contextLabel: '검증된 도구 컨텍스트 (개인정보 없음):',
    appStoreBtn: 'App Store에서 Go2China 다운로드',
    returnToolBtn: '무료 웹 도구로 돌아가기',
    startBtn: 'China Ready Starter Pack ($34.99 · 웹)',
    qrHeading: 'PC에서 보고 계신가요? iPhone 카메라로 스캔',
    qrCaption: '허용 목록의 익명 파라미터만 QR 코드에 담습니다.',
    officialOnlyBanner:
      'ADR-0018 공식 전용 명소: Go2China는 수수료를 받지 않습니다. 공식 포털에서 직접 예약하세요.',
    privacyNote: '개인정보 수집 없음, 외부 추적기 없음, 임의 입력 미출력. 앱 연동과 웹 결제는 엄격히 분리됩니다.',
  },
  fr: {
    kicker: 'GO2CHINA · PONT UNIVERSAL LINK ZÉRO PII',
    heading: 'Ouvrir dans l’app iOS Go2China',
    lead: 'Si Go2China est installée sur votre iPhone, ce lien universel s’ouvre directement dans l’app. Sur ordinateur ou sans l’app, scannez le QR code ci-dessous, revenez à l’outil web gratuit ou consultez le Starter Pack web.',
    contextLabel: 'Contexte d’outil vérifié (zéro PII) :',
    appStoreBtn: 'Télécharger Go2China sur l’App Store',
    returnToolBtn: 'Retourner à l’outil web gratuit',
    startBtn: 'China Ready Starter Pack ($34.99 · Web)',
    qrHeading: 'Sur ordinateur ? Scannez avec l’iPhone',
    qrCaption: 'Encode uniquement des paramètres anonymes autorisés sur go2china.space.',
    officialOnlyBanner:
      'ADR-0018 Site officiel uniquement : Go2China ne perçoit aucune commission. Réservez sur le portail officiel.',
    privacyNote: 'Zéro PII, zéro traceur tiers, aucun écho d’entrée arbitraire. Lien app et paiement web strictement séparés.',
  },
  es: {
    kicker: 'GO2CHINA · PUENTE UNIVERSAL LINK CERO PII',
    heading: 'Abrir en la app iOS Go2China',
    lead: 'Si Go2China está instalada en tu iPhone, este Universal Link abre directamente la app. En ordenador o sin la app instalada, escanea el código QR, vuelve a la herramienta web gratuita o consulta el Starter Pack web.',
    contextLabel: 'Contexto verificado de la herramienta (cero PII):',
    appStoreBtn: 'Descargar Go2China en el App Store',
    returnToolBtn: 'Volver a la herramienta web gratuita',
    startBtn: 'China Ready Starter Pack ($34.99 · Web)',
    qrHeading: '¿En ordenador? Escanea con la cámara del iPhone',
    qrCaption: 'Solo codifica parámetros anónimos permitidos en go2china.space.',
    officialOnlyBanner:
      'ADR-0018 Solo canal oficial: Go2China no recibe comisión en esta atracción. Reserva en el portal oficial.',
    privacyNote: 'Cero PII, cero rastreadores y sin eco de texto libre. El enlace a la app y el pago web están estrictamente separados.',
  },
  ru: {
    kicker: 'GO2CHINA · UNIVERSAL LINK БЕЗ ПДн',
    heading: 'Открыть в приложении Go2China для iOS',
    lead: 'Если на вашем iPhone установлено приложение Go2China, ссылка откроется прямо в нём. На компьютере или без приложения отсканируйте QR-код, вернитесь к бесплатному инструменту или посмотрите веб-пакет Starter Pack.',
    contextLabel: 'Проверенный контекст инструмента (без ПДн):',
    appStoreBtn: 'Скачать Go2China в App Store',
    returnToolBtn: 'Вернуться к бесплатному веб-инструменту',
    startBtn: 'China Ready Starter Pack ($34.99 · Веб)',
    qrHeading: 'На компьютере? Отсканируйте камерой iPhone',
    qrCaption: 'QR-код содержит только разрешённые анонимные параметры go2china.space.',
    officialOnlyBanner:
      'ADR-0018 Только официальный канал: Go2China не берёт комиссию за этот объект. Бронируйте на официальном сайте.',
    privacyNote: 'Без ПДн, без сторонних трекеров, без вывода произвольного ввода. Переход в приложение и веб-оплата разделены.',
  },
  de: {
    kicker: 'GO2CHINA · UNIVERSAL-LINK-BRÜCKE OHNE PII',
    heading: 'In der Go2China iOS App öffnen',
    lead: 'Ist Go2China auf Ihrem iPhone installiert, öffnet dieser Universal Link direkt in der App. Am Desktop oder ohne App scannen Sie den QR-Code, kehren zum kostenlosen Web-Tool zurück oder prüfen das Web-Starter-Pack.',
    contextLabel: 'Geprüfter Tool-Kontext (ohne PII):',
    appStoreBtn: 'Go2China im App Store laden',
    returnToolBtn: 'Zurück zum kostenlosen Web-Tool',
    startBtn: 'China Ready Starter Pack ($34.99 · Web)',
    qrHeading: 'Am Computer? Mit der iPhone-Kamera scannen',
    qrCaption: 'Kodiert ausschließlich freigegebene anonyme Parameter auf go2china.space.',
    officialOnlyBanner:
      'ADR-0018 Nur offizieller Kanal: Go2China erhält für diesen Ort keine Provision. Bitte direkt offiziell buchen.',
    privacyNote: 'Keine PII, keine Drittanbieter-Tracker, kein Echo beliebiger Eingaben. App-Übergabe und Web-Checkout sind strikt getrennt.',
  },
  ar: {
    kicker: 'GO2CHINA · جسر الرابط الشامل دون بيانات شخصية',
    heading: 'افتح في تطبيق Go2China لنظام iOS',
    lead: 'إذا كان تطبيق Go2China مثبتاً على جهاز iPhone، فسيفتح هذا الرابط الشامل داخل التطبيق مباشرة. على الحاسوب أو دون التطبيق، امسح رمز QR أدناه أو عد إلى الأداة المجانية على الويب.',
    contextLabel: 'سياق الأداة الموثّق (دون بيانات شخصية):',
    appStoreBtn: 'تنزيل Go2China من App Store',
    returnToolBtn: 'العودة إلى الأداة المجانية على الويب',
    startBtn: 'باقة البداية ($34.99 · الويب)',
    qrHeading: 'على الحاسوب؟ امسح بكاميرا iPhone',
    qrCaption: 'يرمّز فقط المعاملات المسموحة والمجهولة على go2china.space.',
    officialOnlyBanner:
      'ADR-0018 قناة رسمية فقط: لا تتقاضى Go2China أي عمولة على هذا المعلم. احجز مباشرة عبر البوابة الرسمية.',
    privacyNote: 'دون بيانات شخصية، دون متتبعات خارجية، ودون عرض أي نص عشوائي من المستخدم. رابط التطبيق مستقل تماماً عن دفع الويب.',
  },
});
