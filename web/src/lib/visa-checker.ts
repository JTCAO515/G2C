// Pure visa-free & 240-hour transit eligibility evaluator backed by arrival_rules.v1.json.
// Zero DOM dependencies so both Astro client islands and offline Node unit tests reuse the exact logic.

export interface OfficialSource {
  url: string;
  publisher: { zh: string; en: string };
  published?: string;
}

export interface ArrivalPolicy {
  id: string;
  kind: string;
  max_stay_days: number;
  valid_from: string | null;
  valid_until: string | null;
  checked_at: string;
  summary: { zh: string; en: string };
  not_covered: { zh: string; en: string };
  sources: OfficialSource[];
}

export interface ArrivalCountry {
  code: string;
  name: { zh: string; en: string };
  policies: string[];
  otherwise: string;
  checked_at: string;
}

export interface ArrivalRulesData {
  data_version: number;
  checked_at: string;
  review_every_days: number;
  official_fallback: OfficialSource[];
  policies: ArrivalPolicy[];
  countries: ArrivalCountry[];
  arrival_card: {
    checked_at: string;
    summary: { zh: string; en: string };
    sources: OfficialSource[];
  };
}

export type OnwardAnswer = 'yes' | 'no' | 'unsure';

export type VisaOutcomeCode =
  | 'invalid_input'
  | 'visa_free_30d'
  | 'visa_free_30d_plus_transit'
  | 'transit_240h'
  | 'transit_conditional'
  | 'transit_conditional_check_official'
  | 'transit_roundtrip_check_official'
  | 'visa_required_roundtrip'
  | 'visa_required_long_stay'
  | 'check_official';

export interface VisaEvaluationResult {
  code: VisaOutcomeCode;
  countryCode: string;
  countryNameEn: string;
  stayDays: number;
  policyIds: string[];
  maxStayDays: number | null;
  validFrom: string | null;
  validUntil: string | null;
  checkedAt: string;
  sources: OfficialSource[];
  requiresOnwardTicket: boolean;
  hasRegionLimit: boolean;
  transitEligibleIfOnward: boolean;
}

function dedupeSources(list: OfficialSource[]): OfficialSource[] {
  const seen = new Set<string>();
  const out: OfficialSource[] = [];
  for (const s of list) {
    if (!seen.has(s.url)) {
      seen.add(s.url);
      out.push(s);
    }
  }
  return out;
}

export function evaluateVisaEligibility(
  input: { countryCode: string; stayDays: number; onwardToThirdRegion: OnwardAnswer },
  rules: ArrivalRulesData,
): VisaEvaluationResult {
  const rawCode = (input.countryCode || '').trim().toUpperCase();
  const stayDays = Number(input.stayDays);
  const onward = input.onwardToThirdRegion;

  if (!rawCode || !Number.isFinite(stayDays) || stayDays < 1 || !Number.isInteger(stayDays)) {
    return {
      code: 'invalid_input',
      countryCode: rawCode,
      countryNameEn: '',
      stayDays: Number.isFinite(stayDays) ? stayDays : 0,
      policyIds: [],
      maxStayDays: null,
      validFrom: null,
      validUntil: null,
      checkedAt: rules.checked_at,
      sources: rules.official_fallback,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  const policyMap = new Map<string, ArrivalPolicy>();
  for (const p of rules.policies) {
    policyMap.set(p.id, p);
  }

  if (rawCode === 'OTHER') {
    return {
      code: 'check_official',
      countryCode: 'OTHER',
      countryNameEn: 'Other passport',
      stayDays,
      policyIds: [],
      maxStayDays: null,
      validFrom: null,
      validUntil: null,
      checkedAt: rules.checked_at,
      sources: rules.official_fallback,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  const country = rules.countries.find((c) => c.code === rawCode);
  if (!country) {
    return {
      code: 'check_official',
      countryCode: rawCode,
      countryNameEn: rawCode,
      stayDays,
      policyIds: [],
      maxStayDays: null,
      validFrom: null,
      validUntil: null,
      checkedAt: rules.checked_at,
      sources: rules.official_fallback,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  const matched = country.policies
    .map((id) => policyMap.get(id))
    .filter((p): p is ArrivalPolicy => Boolean(p));

  const visaFreePolicy = matched.find((p) => p.kind === 'visa_free') || null;
  const transitPolicy = matched.find((p) => p.kind === 'transit') || null;

  if (visaFreePolicy) {
    const sources = dedupeSources([
      ...visaFreePolicy.sources,
      ...(transitPolicy ? transitPolicy.sources : []),
      ...rules.official_fallback,
    ]);
    if (stayDays <= visaFreePolicy.max_stay_days) {
      const hasBoth = Boolean(transitPolicy && stayDays <= transitPolicy.max_stay_days && onward === 'yes');
      return {
        code: hasBoth ? 'visa_free_30d_plus_transit' : 'visa_free_30d',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: hasBoth && transitPolicy ? [visaFreePolicy.id, transitPolicy.id] : [visaFreePolicy.id],
        maxStayDays: visaFreePolicy.max_stay_days,
        validFrom: visaFreePolicy.valid_from,
        validUntil: visaFreePolicy.valid_until,
        checkedAt: country.checked_at || visaFreePolicy.checked_at,
        sources,
        requiresOnwardTicket: false,
        hasRegionLimit: false,
        transitEligibleIfOnward: Boolean(transitPolicy),
      };
    }

    return {
      code: 'visa_required_long_stay',
      countryCode: country.code,
      countryNameEn: country.name.en,
      stayDays,
      policyIds: matched.map((p) => p.id),
      maxStayDays: visaFreePolicy.max_stay_days,
      validFrom: visaFreePolicy.valid_from,
      validUntil: visaFreePolicy.valid_until,
      checkedAt: country.checked_at || visaFreePolicy.checked_at,
      sources,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  if (transitPolicy) {
    const sources = dedupeSources([...transitPolicy.sources, ...rules.official_fallback]);
    if (stayDays > transitPolicy.max_stay_days) {
      return {
        code: 'visa_required_long_stay',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: [transitPolicy.id],
        maxStayDays: transitPolicy.max_stay_days,
        validFrom: transitPolicy.valid_from,
        validUntil: transitPolicy.valid_until,
        checkedAt: country.checked_at || transitPolicy.checked_at,
        sources,
        requiresOnwardTicket: true,
        hasRegionLimit: true,
        transitEligibleIfOnward: false,
      };
    }

    if (onward === 'no') {
      const checkBilateral = country.otherwise === 'check_official';
      return {
        code: checkBilateral ? 'transit_roundtrip_check_official' : 'visa_required_roundtrip',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: [transitPolicy.id],
        maxStayDays: transitPolicy.max_stay_days,
        validFrom: transitPolicy.valid_from,
        validUntil: transitPolicy.valid_until,
        checkedAt: country.checked_at || transitPolicy.checked_at,
        sources,
        requiresOnwardTicket: true,
        hasRegionLimit: true,
        transitEligibleIfOnward: true,
      };
    }

    if (onward === 'unsure') {
      const checkBilateral = country.otherwise === 'check_official';
      return {
        code: checkBilateral ? 'transit_conditional_check_official' : 'transit_conditional',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: [transitPolicy.id],
        maxStayDays: transitPolicy.max_stay_days,
        validFrom: transitPolicy.valid_from,
        validUntil: transitPolicy.valid_until,
        checkedAt: country.checked_at || transitPolicy.checked_at,
        sources,
        requiresOnwardTicket: true,
        hasRegionLimit: true,
        transitEligibleIfOnward: true,
      };
    }

    return {
      code: 'transit_240h',
      countryCode: country.code,
      countryNameEn: country.name.en,
      stayDays,
      policyIds: [transitPolicy.id],
      maxStayDays: transitPolicy.max_stay_days,
      validFrom: transitPolicy.valid_from,
      validUntil: transitPolicy.valid_until,
      checkedAt: country.checked_at || transitPolicy.checked_at,
      sources,
      requiresOnwardTicket: true,
      hasRegionLimit: true,
      transitEligibleIfOnward: true,
    };
  }

  return {
    code: 'check_official',
    countryCode: country.code,
    countryNameEn: country.name.en,
    stayDays,
    policyIds: [],
    maxStayDays: null,
    validFrom: null,
    validUntil: null,
    checkedAt: country.checked_at || rules.checked_at,
    sources: rules.official_fallback,
    requiresOnwardTicket: false,
    hasRegionLimit: false,
    transitEligibleIfOnward: false,
  };
}

// ---------------------------------------------------------------------------
// 240-Hour Visa-Free Transit (TWOV): 65 Official Open Ports, 24 Provinces
// (18 province-wide + 6 city-restricted), 7 Excluded Regions & A->CN->B Route Validator
// Anchored to NIA Dec 2024 (60 ports) + Nov 5, 2025 (+5 Guangdong ports = 65 ports)
// and verified against web/src/data/facts/domains/transit-hubs-and-ports-240h.snapshot.json.
// ---------------------------------------------------------------------------

export type TransitPortMode = 'airport' | 'seaport' | 'rail' | 'land_ferry';

export interface Transit240hPort {
  readonly row: number; // Official NIA 1..65 table row
  readonly id: string;
  readonly provinceKey: string;
  readonly nameEn: string;
  readonly nameZh: string;
  readonly mode: TransitPortMode;
  readonly iata?: string;
  readonly addedNov2025?: boolean;
}

export interface Transit240hProvinceScope {
  readonly provinceKey: string;
  readonly nameEn: string;
  readonly nameZh: string;
  readonly scope: 'province_wide' | 'city_restricted';
  readonly allowedCitiesEn?: readonly string[];
}

export interface Transit240hDestinationCheckOption {
  readonly id: string;
  readonly provinceKey: string;
  readonly nameEn: string;
  readonly nameZh: string;
  readonly allowed: boolean;
  readonly reasonCode:
    | 'province_wide_ok'
    | 'restricted_city_ok'
    | 'outside_restricted_cities'
    | 'excluded_province';
}

export const TRANSIT_240H_PORTS_65: readonly Transit240hPort[] = Object.freeze([
  // 1-2 Beijing (2)
  { row: 1, id: 'bj-pek', provinceKey: 'Beijing', nameEn: 'Beijing Capital Intl Airport', nameZh: '北京首都国际机场口岸', mode: 'airport', iata: 'PEK' },
  { row: 2, id: 'bj-pkx', provinceKey: 'Beijing', nameEn: 'Beijing Daxing Intl Airport', nameZh: '北京大兴国际机场口岸', mode: 'airport', iata: 'PKX' },
  // 3-4 Tianjin (2)
  { row: 3, id: 'tj-tsn', provinceKey: 'Tianjin', nameEn: 'Tianjin Binhai Intl Airport', nameZh: '天津滨海国际机场口岸', mode: 'airport', iata: 'TSN' },
  { row: 4, id: 'tj-sea', provinceKey: 'Tianjin', nameEn: 'Tianjin Seaport (Passenger)', nameZh: '天津海港口岸（客运）', mode: 'seaport' },
  // 5-6 Hebei (2)
  { row: 5, id: 'he-sjw', provinceKey: 'Hebei', nameEn: 'Shijiazhuang Zhengding Intl Airport', nameZh: '石家庄正定国际机场口岸', mode: 'airport', iata: 'SJW' },
  { row: 6, id: 'he-qhd', provinceKey: 'Hebei', nameEn: 'Qinhuangdao Seaport (Passenger)', nameZh: '秦皇岛海港口岸（客运）', mode: 'seaport' },
  // 7-9 Liaoning (3)
  { row: 7, id: 'ln-she', provinceKey: 'Liaoning', nameEn: 'Shenyang Taoxian Intl Airport', nameZh: '沈阳桃仙国际机场口岸', mode: 'airport', iata: 'SHE' },
  { row: 8, id: 'ln-dlc', provinceKey: 'Liaoning', nameEn: 'Dalian Zhoushuizi Intl Airport', nameZh: '大连周水子国际机场口岸', mode: 'airport', iata: 'DLC' },
  { row: 9, id: 'ln-sea', provinceKey: 'Liaoning', nameEn: 'Dalian Seaport (Passenger)', nameZh: '大连海港口岸（客运）', mode: 'seaport' },
  // 10-12 Shanghai (3)
  { row: 10, id: 'sh-sha', provinceKey: 'Shanghai', nameEn: 'Shanghai Hongqiao Intl Airport', nameZh: '上海虹桥国际机场口岸', mode: 'airport', iata: 'SHA' },
  { row: 11, id: 'sh-pvg', provinceKey: 'Shanghai', nameEn: 'Shanghai Pudong Intl Airport', nameZh: '上海浦东国际机场口岸', mode: 'airport', iata: 'PVG' },
  { row: 12, id: 'sh-sea', provinceKey: 'Shanghai', nameEn: 'Shanghai Seaport (Passenger)', nameZh: '上海海港口岸（客运）', mode: 'seaport' },
  // 13-16 Jiangsu (4)
  { row: 13, id: 'js-nkg', provinceKey: 'Jiangsu', nameEn: 'Nanjing Lukou Intl Airport', nameZh: '南京禄口国际机场口岸', mode: 'airport', iata: 'NKG' },
  { row: 14, id: 'js-wux', provinceKey: 'Jiangsu', nameEn: 'Sunan Shuofang Intl Airport', nameZh: '苏南硕放国际机场口岸', mode: 'airport', iata: 'WUX' },
  { row: 15, id: 'js-yty', provinceKey: 'Jiangsu', nameEn: 'Yangzhou Taizhou Intl Airport', nameZh: '扬州泰州国际机场口岸', mode: 'airport', iata: 'YTY' },
  { row: 16, id: 'js-lyg', provinceKey: 'Jiangsu', nameEn: 'Lianyungang Seaport (Passenger)', nameZh: '连云港海港口岸（客运）', mode: 'seaport' },
  // 17-22 Zhejiang (6)
  { row: 17, id: 'zj-hgh', provinceKey: 'Zhejiang', nameEn: 'Hangzhou Xiaoshan Intl Airport', nameZh: '杭州萧山国际机场口岸', mode: 'airport', iata: 'HGH' },
  { row: 18, id: 'zj-ngb', provinceKey: 'Zhejiang', nameEn: 'Ningbo Lishe Intl Airport', nameZh: '宁波栎社国际机场口岸', mode: 'airport', iata: 'NGB' },
  { row: 19, id: 'zj-wnz', provinceKey: 'Zhejiang', nameEn: 'Wenzhou Longwan Intl Airport', nameZh: '温州龙湾国际机场口岸', mode: 'airport', iata: 'WNZ' },
  { row: 20, id: 'zj-yiw', provinceKey: 'Zhejiang', nameEn: 'Yiwu Airport', nameZh: '义乌机场口岸', mode: 'airport', iata: 'YIW' },
  { row: 21, id: 'zj-wzp', provinceKey: 'Zhejiang', nameEn: 'Wenzhou Seaport (Passenger)', nameZh: '温州港口岸（客运）', mode: 'seaport' },
  { row: 22, id: 'zj-zsp', provinceKey: 'Zhejiang', nameEn: 'Zhoushan Seaport (Passenger)', nameZh: '舟山港口岸（客运）', mode: 'seaport' },
  // 23-24 Anhui (2)
  { row: 23, id: 'ah-hfe', provinceKey: 'Anhui', nameEn: 'Hefei Xinqiao Intl Airport', nameZh: '合肥新桥国际机场口岸', mode: 'airport', iata: 'HFE' },
  { row: 24, id: 'ah-txn', provinceKey: 'Anhui', nameEn: 'Huangshan Tunxi Intl Airport', nameZh: '黄山屯溪国际机场口岸', mode: 'airport', iata: 'TXN' },
  // 25-29 Fujian (5)
  { row: 25, id: 'fj-foc', provinceKey: 'Fujian', nameEn: 'Fuzhou Changle Intl Airport', nameZh: '福州长乐国际机场口岸', mode: 'airport', iata: 'FOC' },
  { row: 26, id: 'fj-xmn', provinceKey: 'Fujian', nameEn: 'Xiamen Gaoqi Intl Airport', nameZh: '厦门高崎国际机场口岸', mode: 'airport', iata: 'XMN' },
  { row: 27, id: 'fj-jjn', provinceKey: 'Fujian', nameEn: 'Quanzhou Jinjiang Intl Airport', nameZh: '泉州晋江国际机场口岸', mode: 'airport', iata: 'JJN' },
  { row: 28, id: 'fj-wus', provinceKey: 'Fujian', nameEn: 'Wuyishan Airport', nameZh: '武夷山机场口岸', mode: 'airport', iata: 'WUS' },
  { row: 29, id: 'fj-sea', provinceKey: 'Fujian', nameEn: 'Xiamen Seaport (Passenger)', nameZh: '厦门海港口岸（客运）', mode: 'seaport' },
  // 30-34 Shandong (5)
  { row: 30, id: 'sd-tna', provinceKey: 'Shandong', nameEn: 'Jinan Yaoqiang Intl Airport', nameZh: '济南遥墙国际机场口岸', mode: 'airport', iata: 'TNA' },
  { row: 31, id: 'sd-tao', provinceKey: 'Shandong', nameEn: 'Qingdao Jiaodong Intl Airport', nameZh: '青岛胶东国际机场口岸', mode: 'airport', iata: 'TAO' },
  { row: 32, id: 'sd-ynt', provinceKey: 'Shandong', nameEn: 'Yantai Penglai Intl Airport', nameZh: '烟台蓬莱国际机场口岸', mode: 'airport', iata: 'YNT' },
  { row: 33, id: 'sd-weh', provinceKey: 'Shandong', nameEn: 'Weihai Dashuibo Intl Airport', nameZh: '威海大水泊国际机场口岸', mode: 'airport', iata: 'WEH' },
  { row: 34, id: 'sd-sea', provinceKey: 'Shandong', nameEn: 'Qingdao Seaport (Passenger)', nameZh: '青岛海港口岸（客运）', mode: 'seaport' },
  // 35 Henan (1)
  { row: 35, id: 'ha-cgo', provinceKey: 'Henan', nameEn: 'Zhengzhou Xinzheng Intl Airport', nameZh: '郑州新郑国际机场口岸', mode: 'airport', iata: 'CGO' },
  // 36 Hubei (1)
  { row: 36, id: 'hb-wuh', provinceKey: 'Hubei', nameEn: 'Wuhan Tianhe Intl Airport', nameZh: '武汉天河国际机场口岸', mode: 'airport', iata: 'WUH' },
  // 37-38 Hunan (2)
  { row: 37, id: 'hn-csx', provinceKey: 'Hunan', nameEn: 'Changsha Huanghua Intl Airport', nameZh: '长沙黄花国际机场口岸', mode: 'airport', iata: 'CSX' },
  { row: 38, id: 'hn-dyg', provinceKey: 'Hunan', nameEn: 'Zhangjiajie Hehua Intl Airport', nameZh: '张家界荷花国际机场口岸', mode: 'airport', iata: 'DYG' },
  // 39-48 Guangdong (10, incl. 5 added Nov 5, 2025)
  { row: 39, id: 'gd-can', provinceKey: 'Guangdong', nameEn: 'Guangzhou Baiyun Intl Airport', nameZh: '广州白云国际机场口岸', mode: 'airport', iata: 'CAN' },
  { row: 40, id: 'gd-szx', provinceKey: 'Guangdong', nameEn: "Shenzhen Bao'an Intl Airport", nameZh: '深圳宝安国际机场口岸', mode: 'airport', iata: 'SZX' },
  { row: 41, id: 'gd-swa', provinceKey: 'Guangdong', nameEn: 'Jieyang Chaoshan Intl Airport', nameZh: '揭阳潮汕国际机场口岸', mode: 'airport', iata: 'SWA' },
  { row: 42, id: 'gd-nsa', provinceKey: 'Guangdong', nameEn: 'Nansha Seaport (Passenger)', nameZh: '南沙港口岸（客运）', mode: 'seaport' },
  { row: 43, id: 'gd-skp', provinceKey: 'Guangdong', nameEn: 'Shekou Seaport (Passenger)', nameZh: '蛇口港口岸（客运）', mode: 'seaport' },
  { row: 44, id: 'gd-paz', provinceKey: 'Guangdong', nameEn: 'Guangzhou Pazhou Ferry Terminal', nameZh: '广州琶洲客运港口岸', mode: 'land_ferry', addedNov2025: true },
  { row: 45, id: 'gd-hq', provinceKey: 'Guangdong', nameEn: 'Hengqin Port (Zhuhai–Macao)', nameZh: '横琴口岸', mode: 'land_ferry', addedNov2025: true },
  { row: 46, id: 'gd-hzmb', provinceKey: 'Guangdong', nameEn: 'Hong Kong–Zhuhai–Macao Bridge Port', nameZh: '港珠澳大桥口岸', mode: 'land_ferry', addedNov2025: true },
  { row: 47, id: 'gd-zsp', provinceKey: 'Guangdong', nameEn: 'Zhongshan Passenger Port', nameZh: '中山港口岸', mode: 'land_ferry', addedNov2025: true },
  { row: 48, id: 'gd-xwk', provinceKey: 'Guangdong', nameEn: 'West Kowloon Station Port (HSR)', nameZh: '广深港高铁西九龙站口岸', mode: 'rail', addedNov2025: true },
  // 49-50 Hainan (2)
  { row: 49, id: 'hi-hak', provinceKey: 'Hainan', nameEn: 'Haikou Meilan Intl Airport', nameZh: '海口美兰国际机场口岸', mode: 'airport', iata: 'HAK' },
  { row: 50, id: 'hi-syx', provinceKey: 'Hainan', nameEn: 'Sanya Phoenix Intl Airport', nameZh: '三亚凤凰国际机场口岸', mode: 'airport', iata: 'SYX' },
  // 51 Chongqing (1)
  { row: 51, id: 'cq-ckg', provinceKey: 'Chongqing', nameEn: 'Chongqing Jiangbei Intl Airport', nameZh: '重庆江北国际机场口岸', mode: 'airport', iata: 'CKG' },
  // 52 Guizhou (1)
  { row: 52, id: 'gz-kwe', provinceKey: 'Guizhou', nameEn: 'Guiyang Longdongbao Intl Airport', nameZh: '贵阳龙洞堡国际机场口岸', mode: 'airport', iata: 'KWE' },
  // 53 Shaanxi (1)
  { row: 53, id: 'sn-xiy', provinceKey: 'Shaanxi', nameEn: "Xi'an Xianyang Intl Airport", nameZh: '西安咸阳国际机场口岸', mode: 'airport', iata: 'XIY' },
  // 54 Shanxi (1 — city-restricted: Taiyuan, Datong)
  { row: 54, id: 'sx-tyn', provinceKey: 'Shanxi', nameEn: 'Taiyuan Wusu Intl Airport', nameZh: '太原武宿国际机场口岸', mode: 'airport', iata: 'TYN' },
  // 55 Heilongjiang (1 — city-restricted: Harbin)
  { row: 55, id: 'hl-hrb', provinceKey: 'Heilongjiang', nameEn: 'Harbin Taiping Intl Airport', nameZh: '哈尔滨太平国际机场口岸', mode: 'airport', iata: 'HRB' },
  // 56 Jiangxi (1 — city-restricted: Nanchang, Jingdezhen)
  { row: 56, id: 'jx-khn', provinceKey: 'Jiangxi', nameEn: 'Nanchang Changbei Intl Airport', nameZh: '南昌昌北国际机场口岸', mode: 'airport', iata: 'KHN' },
  // 57-60 Guangxi (4 — city-restricted: 12 cities)
  { row: 57, id: 'gx-nng', provinceKey: 'Guangxi', nameEn: 'Nanning Wuxu Intl Airport', nameZh: '南宁吴圩国际机场口岸', mode: 'airport', iata: 'NNG' },
  { row: 58, id: 'gx-kwl', provinceKey: 'Guangxi', nameEn: 'Guilin Liangjiang Intl Airport', nameZh: '桂林两江国际机场口岸', mode: 'airport', iata: 'KWL' },
  { row: 59, id: 'gx-bhy', provinceKey: 'Guangxi', nameEn: 'Beihai Fucheng Airport', nameZh: '北海福成机场口岸', mode: 'airport', iata: 'BHY' },
  { row: 60, id: 'gx-sea', provinceKey: 'Guangxi', nameEn: 'Beihai Seaport (Passenger)', nameZh: '北海海港口岸（客运）', mode: 'seaport' },
  // 61-62 Sichuan (2 — city-restricted: 11 cities)
  { row: 61, id: 'sc-ctu', provinceKey: 'Sichuan', nameEn: 'Chengdu Shuangliu Intl Airport', nameZh: '成都双流国际机场口岸', mode: 'airport', iata: 'CTU' },
  { row: 62, id: 'sc-tfu', provinceKey: 'Sichuan', nameEn: 'Chengdu Tianfu Intl Airport', nameZh: '成都天府国际机场口岸', mode: 'airport', iata: 'TFU' },
  // 63-65 Yunnan (3 — city-restricted: 9 cities/prefectures)
  { row: 63, id: 'yn-kmg', provinceKey: 'Yunnan', nameEn: 'Kunming Changshui Intl Airport', nameZh: '昆明长水国际机场口岸', mode: 'airport', iata: 'KMG' },
  { row: 64, id: 'yn-ljg', provinceKey: 'Yunnan', nameEn: 'Lijiang Sanyi Intl Airport', nameZh: '丽江三义国际机场口岸', mode: 'airport', iata: 'LJG' },
  { row: 65, id: 'yn-mhn', provinceKey: 'Yunnan', nameEn: 'Mohan Railway Port (China–Laos HSR)', nameZh: '磨憨铁路口岸', mode: 'rail' },
]);

export const TRANSIT_240H_PROVINCES_24: readonly Transit240hProvinceScope[] = Object.freeze([
  { provinceKey: 'Beijing', nameEn: 'Beijing', nameZh: '北京', scope: 'province_wide' },
  { provinceKey: 'Tianjin', nameEn: 'Tianjin', nameZh: '天津', scope: 'province_wide' },
  { provinceKey: 'Hebei', nameEn: 'Hebei', nameZh: '河北', scope: 'province_wide' },
  { provinceKey: 'Liaoning', nameEn: 'Liaoning', nameZh: '辽宁', scope: 'province_wide' },
  { provinceKey: 'Shanghai', nameEn: 'Shanghai', nameZh: '上海', scope: 'province_wide' },
  { provinceKey: 'Jiangsu', nameEn: 'Jiangsu', nameZh: '江苏', scope: 'province_wide' },
  { provinceKey: 'Zhejiang', nameEn: 'Zhejiang', nameZh: '浙江', scope: 'province_wide' },
  { provinceKey: 'Anhui', nameEn: 'Anhui', nameZh: '安徽', scope: 'province_wide' },
  { provinceKey: 'Fujian', nameEn: 'Fujian', nameZh: '福建', scope: 'province_wide' },
  { provinceKey: 'Shandong', nameEn: 'Shandong', nameZh: '山东', scope: 'province_wide' },
  { provinceKey: 'Henan', nameEn: 'Henan', nameZh: '河南', scope: 'province_wide' },
  { provinceKey: 'Hubei', nameEn: 'Hubei', nameZh: '湖北', scope: 'province_wide' },
  { provinceKey: 'Hunan', nameEn: 'Hunan', nameZh: '湖南', scope: 'province_wide' },
  { provinceKey: 'Guangdong', nameEn: 'Guangdong', nameZh: '广东', scope: 'province_wide' },
  { provinceKey: 'Hainan', nameEn: 'Hainan', nameZh: '海南', scope: 'province_wide' },
  { provinceKey: 'Chongqing', nameEn: 'Chongqing', nameZh: '重庆', scope: 'province_wide' },
  { provinceKey: 'Guizhou', nameEn: 'Guizhou', nameZh: '贵州', scope: 'province_wide' },
  { provinceKey: 'Shaanxi', nameEn: 'Shaanxi', nameZh: '陕西', scope: 'province_wide' },
  { provinceKey: 'Shanxi', nameEn: 'Shanxi', nameZh: '山西', scope: 'city_restricted', allowedCitiesEn: ['Taiyuan', 'Datong'] },
  { provinceKey: 'Heilongjiang', nameEn: 'Heilongjiang', nameZh: '黑龙江', scope: 'city_restricted', allowedCitiesEn: ['Harbin'] },
  { provinceKey: 'Jiangxi', nameEn: 'Jiangxi', nameZh: '江西', scope: 'city_restricted', allowedCitiesEn: ['Nanchang', 'Jingdezhen'] },
  {
    provinceKey: 'Guangxi',
    nameEn: 'Guangxi',
    nameZh: '广西',
    scope: 'city_restricted',
    allowedCitiesEn: ['Nanning', 'Liuzhou', 'Guilin', 'Wuzhou', 'Beihai', 'Fangchenggang', 'Qinzhou', 'Guigang', 'Yulin', 'Hezhou', 'Hechi', 'Laibin'],
  },
  {
    provinceKey: 'Sichuan',
    nameEn: 'Sichuan',
    nameZh: '四川',
    scope: 'city_restricted',
    allowedCitiesEn: ['Chengdu', 'Zigong', 'Luzhou', 'Deyang', 'Suining', 'Neijiang', 'Leshan', 'Yibin', "Ya'an", 'Meishan', 'Ziyang'],
  },
  {
    provinceKey: 'Yunnan',
    nameEn: 'Yunnan',
    nameZh: '云南',
    scope: 'city_restricted',
    allowedCitiesEn: ['Kunming', 'Yuxi', 'Chuxiong', 'Honghe', 'Wenshan', "Pu'er", 'Xishuangbanna', 'Dali', 'Lijiang'],
  },
]);

export const TRANSIT_240H_EXCLUDED_PROVINCES_7 = Object.freeze([
  'Inner Mongolia',
  'Jilin',
  'Gansu',
  'Qinghai',
  'Ningxia',
  'Xinjiang',
  'Tibet',
] as const);

export const TRANSIT_240H_STOPOVER_CHECKS: readonly Transit240hDestinationCheckOption[] = Object.freeze([
  // Popular allowed destinations (province-wide + inside 6 restricted lists)
  { id: 'shanghai-suzhou-hangzhou', provinceKey: 'Shanghai', nameEn: 'Shanghai / Suzhou / Hangzhou (Yangtze Delta)', nameZh: '上海 / 苏州 / 杭州（全域开放）', allowed: true, reasonCode: 'province_wide_ok' },
  { id: 'beijing-tianjin-xian', provinceKey: 'Beijing', nameEn: "Beijing / Tianjin / Xi'an", nameZh: '北京 / 天津 / 西安（全域开放）', allowed: true, reasonCode: 'province_wide_ok' },
  { id: 'guangdong-gba', provinceKey: 'Guangdong', nameEn: 'Guangzhou / Shenzhen / Zhuhai (Guangdong)', nameZh: '广州 / 深圳 / 珠海（广东全域）', allowed: true, reasonCode: 'province_wide_ok' },
  { id: 'zhangjiajie-changsha', provinceKey: 'Hunan', nameEn: 'Zhangjiajie / Changsha (Hunan)', nameZh: '张家界 / 长沙（湖南全域）', allowed: true, reasonCode: 'province_wide_ok' },
  { id: 'huangshan-hefei', provinceKey: 'Anhui', nameEn: 'Huangshan / Hefei (Anhui)', nameZh: '黄山 / 合肥（安徽全域）', allowed: true, reasonCode: 'province_wide_ok' },
  { id: 'chengdu-leshan-deyang', provinceKey: 'Sichuan', nameEn: 'Chengdu / Leshan / Deyang-Sanxingdui (Sichuan 11 cities)', nameZh: '成都 / 乐山 / 德阳三星堆（四川限区 11 市）', allowed: true, reasonCode: 'restricted_city_ok' },
  { id: 'kunming-dali-lijiang-banna', provinceKey: 'Yunnan', nameEn: 'Kunming / Dali / Lijiang / Xishuangbanna (Yunnan 9 cities)', nameZh: '昆明 / 大理 / 丽江 / 西双版纳（云南限区 9 市州）', allowed: true, reasonCode: 'restricted_city_ok' },
  { id: 'guilin-nanning-beihai', provinceKey: 'Guangxi', nameEn: 'Guilin / Yangshuo / Nanning / Beihai (Guangxi 12 cities)', nameZh: '桂林 / 阳朔 / 南宁 / 北海（广西限区 12 市）', allowed: true, reasonCode: 'restricted_city_ok' },
  { id: 'taiyuan-datong', provinceKey: 'Shanxi', nameEn: 'Taiyuan / Datong (Shanxi 2 cities only)', nameZh: '太原 / 大同（山西仅限 2 市）', allowed: true, reasonCode: 'restricted_city_ok' },
  { id: 'harbin-city', provinceKey: 'Heilongjiang', nameEn: 'Harbin only (Heilongjiang)', nameZh: '哈尔滨市（黑龙江仅限哈尔滨）', allowed: true, reasonCode: 'restricted_city_ok' },
  { id: 'nanchang-jingdezhen', provinceKey: 'Jiangxi', nameEn: 'Nanchang / Jingdezhen (Jiangxi 2 cities only)', nameZh: '南昌 / 景德镇（江西仅限 2 市）', allowed: true, reasonCode: 'restricted_city_ok' },
  // High-frequency out-of-scope traps inside the 6 city-restricted provinces
  { id: 'jiuzhaigou-aba', provinceKey: 'Sichuan', nameEn: 'Jiuzhaigou / Aba / Ganzi (Sichuan — OUTSIDE 11-city limit)', nameZh: '九寨沟 / 阿坝州 / 甘孜州（超出四川 11 市限区）', allowed: false, reasonCode: 'outside_restricted_cities' },
  { id: 'shangrila-diqing', provinceKey: 'Yunnan', nameEn: 'Shangri-La / Diqing (Yunnan — OUTSIDE 9-city limit)', nameZh: '香格里拉 / 迪庆州（超出云南 9 市州限区）', allowed: false, reasonCode: 'outside_restricted_cities' },
  { id: 'pingyao-jinzhong', provinceKey: 'Shanxi', nameEn: 'Pingyao Ancient City / Jinzhong (Shanxi — OUTSIDE Taiyuan/Datong)', nameZh: '平遥古城 / 晋中（超出山西太原/大同限区）', allowed: false, reasonCode: 'outside_restricted_cities' },
  { id: 'snow-town-mudanjiang', provinceKey: 'Heilongjiang', nameEn: 'China Snow Town / Mudanjiang (Heilongjiang — OUTSIDE Harbin)', nameZh: '雪乡 / 牡丹江（超出黑龙江哈尔滨限区）', allowed: false, reasonCode: 'outside_restricted_cities' },
  { id: 'detian-chongzuo', provinceKey: 'Guangxi', nameEn: 'Detian Falls / Chongzuo (Guangxi — OUTSIDE 12-city limit)', nameZh: '德天瀑布 / 崇左（超出广西 12 市限区）', allowed: false, reasonCode: 'outside_restricted_cities' },
  // Excluded 7 provinces / regions
  { id: 'dunhuang-gansu', provinceKey: 'Gansu', nameEn: 'Dunhuang / Lanzhou (Gansu — NOT in 24 provinces)', nameZh: '敦煌 / 兰州（甘肃不在 24 省名单）', allowed: false, reasonCode: 'excluded_province' },
  { id: 'lhasa-tibet', provinceKey: 'Tibet', nameEn: 'Lhasa (Tibet — NOT in 24 provinces; separate Tibet permit)', nameZh: '拉萨（西藏不在 24 省名单，需另办入藏函）', allowed: false, reasonCode: 'excluded_province' },
  { id: 'urumqi-xinjiang', provinceKey: 'Xinjiang', nameEn: 'Urumqi / Kashgar (Xinjiang — NOT in 24 provinces)', nameZh: '乌鲁木齐 / 喀什（新疆不在 24 省名单）', allowed: false, reasonCode: 'excluded_province' },
  { id: 'hohhot-inner-mongolia', provinceKey: 'Inner Mongolia', nameEn: 'Hohhot (Inner Mongolia — NOT in 24 provinces)', nameZh: '呼和浩特（内蒙古不在 24 省名单）', allowed: false, reasonCode: 'excluded_province' },
  { id: 'changbaishan-jilin', provinceKey: 'Jilin', nameEn: 'Changbai Mountain / Changchun (Jilin — NOT in 24 provinces)', nameZh: '长白山 / 长春（吉林不在 24 省名单）', allowed: false, reasonCode: 'excluded_province' },
]);

export const NON_240H_ENTRY_PORT_IDS = Object.freeze([
  'non-240h-luohu',
  'non-240h-futian',
  'non-240h-shenzhenbay',
  'non-240h-huanggang',
  'non-240h-gongbei',
  'non-240h-qingmao',
  'non-240h-mohan-hwy',
] as const);

export interface Transit240hRouteInput {
  originRegion: string; // e.g. 'US', 'HK', 'JP', 'MO', 'TW', 'GB', 'SG', 'KR', 'AU', 'EU'
  destRegion: string;
  entryPortId: string;
  exitPortId: string;
  stopoverCityId?: string;
  entryDateIso?: string;
}

export type Transit240hRouteStatus =
  | 'ok'
  | 'blocked_roundtrip_same_region'
  | 'blocked_entry_port_ineligible'
  | 'blocked_exit_port_ineligible'
  | 'blocked_stopover_outside_restricted'
  | 'blocked_stopover_excluded_province';

export interface Transit240hRouteResult {
  valid: boolean;
  status: Transit240hRouteStatus;
  tone: 'ok' | 'warn' | 'info';
  originRegion: string;
  destRegion: string;
  hkMacaoTaiwanAsThirdRegion: boolean;
  entryPort: Transit240hPort | null;
  exitPort: Transit240hPort | null;
  stopover: Transit240hDestinationCheckOption | null;
  crossProvince: boolean;
  clockStartIso: string | null; // Next day 00:00 CST
  deadlineDateIso: string | null; // Entry date + 10 days (23:59 CST)
  deadlineUtcMs: number | null; // Exact UTC ms for entryDate+10d 23:59 CST (for .ics export)
}

function addDaysIso(isoDate: string, delta: number): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((isoDate || '').trim());
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  const check = new Date(Date.UTC(y, mo - 1, d));
  if (check.getUTCFullYear() !== y || check.getUTCMonth() !== mo - 1 || check.getUTCDate() !== d) {
    return null;
  }
  const shifted = new Date(Date.UTC(y, mo - 1, d + delta));
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${shifted.getUTCFullYear()}-${pad(shifted.getUTCMonth() + 1)}-${pad(shifted.getUTCDate())}`;
}

export function evaluateTransit240hRoute(input: Transit240hRouteInput): Transit240hRouteResult {
  const originRegion = (input.originRegion || '').trim().toUpperCase();
  const destRegion = (input.destRegion || '').trim().toUpperCase();
  const entryPort = TRANSIT_240H_PORTS_65.find((p) => p.id === input.entryPortId) ?? null;
  const exitPort = TRANSIT_240H_PORTS_65.find((p) => p.id === input.exitPortId) ?? null;
  const stopover = input.stopoverCityId
    ? TRANSIT_240H_STOPOVER_CHECKS.find((s) => s.id === input.stopoverCityId) ?? null
    : null;

  const hkMacaoTaiwanAsThirdRegion =
    originRegion !== destRegion &&
    (['HK', 'MO', 'TW'].includes(originRegion) || ['HK', 'MO', 'TW'].includes(destRegion));

  const clockStartIso = input.entryDateIso ? addDaysIso(input.entryDateIso, 1) : null;
  const deadlineDateIso = input.entryDateIso ? addDaysIso(input.entryDateIso, 10) : null;
  let deadlineUtcMs: number | null = null;
  if (deadlineDateIso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(deadlineDateIso);
    if (m) {
      // 23:59 CST (UTC+8) -> subtract 8 hours
      deadlineUtcMs =
        Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 23, 59, 0) - 8 * 60 * 60 * 1000;
    }
  }

  const crossProvince = Boolean(entryPort && exitPort && entryPort.provinceKey !== exitPort.provinceKey);

  if (!originRegion || !destRegion || originRegion === destRegion) {
    return {
      valid: false,
      status: 'blocked_roundtrip_same_region',
      tone: 'warn',
      originRegion,
      destRegion,
      hkMacaoTaiwanAsThirdRegion: false,
      entryPort,
      exitPort,
      stopover,
      crossProvince,
      clockStartIso,
      deadlineDateIso,
      deadlineUtcMs,
    };
  }

  if (!entryPort) {
    return {
      valid: false,
      status: 'blocked_entry_port_ineligible',
      tone: 'warn',
      originRegion,
      destRegion,
      hkMacaoTaiwanAsThirdRegion,
      entryPort: null,
      exitPort,
      stopover,
      crossProvince: false,
      clockStartIso,
      deadlineDateIso,
      deadlineUtcMs,
    };
  }

  if (!exitPort) {
    return {
      valid: false,
      status: 'blocked_exit_port_ineligible',
      tone: 'warn',
      originRegion,
      destRegion,
      hkMacaoTaiwanAsThirdRegion,
      entryPort,
      exitPort: null,
      stopover,
      crossProvince: false,
      clockStartIso,
      deadlineDateIso,
      deadlineUtcMs,
    };
  }

  if (stopover && !stopover.allowed) {
    return {
      valid: false,
      status:
        stopover.reasonCode === 'excluded_province'
          ? 'blocked_stopover_excluded_province'
          : 'blocked_stopover_outside_restricted',
      tone: 'warn',
      originRegion,
      destRegion,
      hkMacaoTaiwanAsThirdRegion,
      entryPort,
      exitPort,
      stopover,
      crossProvince,
      clockStartIso,
      deadlineDateIso,
      deadlineUtcMs,
    };
  }

  return {
    valid: true,
    status: 'ok',
    tone: 'ok',
    originRegion,
    destRegion,
    hkMacaoTaiwanAsThirdRegion,
    entryPort,
    exitPort,
    stopover,
    crossProvince,
    clockStartIso,
    deadlineDateIso,
    deadlineUtcMs,
  };
}
