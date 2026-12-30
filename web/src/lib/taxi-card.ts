// Pure client-side logic for the Large-Type Chinese Taxi Card Generator.
// Zero external APIs, zero server upload, zero PII enforcement.

export interface TaxiPresetDestination {
  id: string;
  cityEn: string;
  cityZh: string;
  nameEn: string;
  nameZh: string;
  pinyin: string;
  addressZh: string;
  addressEn: string;
}

export interface TaxiPhraseOption {
  id: string;
  zh: string;
  pinyin: string;
  en: string;
}

export interface TaxiPiiWarning {
  kind: 'room_number' | 'phone_number' | 'passport_or_id' | 'email';
  matchPreview: string;
}

export interface TaxiCardModel {
  valid: boolean;
  destinationZh: string;
  pinyin: string;
  addressZh: string;
  referenceEn: string;
  leadZh: string;
  leadPinyin: string;
  selectedPhrases: TaxiPhraseOption[];
  piiWarnings: TaxiPiiWarning[];
}

export const TAXI_LEAD_ZH = '师傅您好，请送我去这里，谢谢！';
export const TAXI_LEAD_PINYIN = 'Shīfu nín hǎo, qǐng sòng wǒ qù zhèlǐ, xièxie!';

export const TAXI_PRESET_DESTINATIONS: TaxiPresetDestination[] = [
  {
    id: 'beijing-palace-museum',
    cityEn: 'Beijing',
    cityZh: '北京',
    nameEn: 'The Palace Museum (Forbidden City — Meridian Gate)',
    nameZh: '故宫博物院（午门入口）',
    pinyin: 'Gùgōng Bówùyuàn (Wǔmén Rùkǒu)',
    addressZh: '北京市东城区景山前街4号',
    addressEn: '4 Jingshan Front St, Dongcheng District, Beijing',
  },
  {
    id: 'beijing-peking-south',
    cityEn: 'Beijing',
    cityZh: '北京',
    nameEn: 'Beijing South Railway Station (High-Speed Rail)',
    nameZh: '北京南站（高铁出发层）',
    pinyin: 'Běijīng Nánzhàn (Gāotiě Chūfācéng)',
    addressZh: '北京市丰台区永外大街车站路12号',
    addressEn: '12 Chezhan Rd, Fengtai District, Beijing',
  },
  {
    id: 'beijing-daxing-airport',
    cityEn: 'Beijing',
    cityZh: '北京',
    nameEn: 'Beijing Daxing International Airport (PKX)',
    nameZh: '北京大兴国际机场（出发层）',
    pinyin: 'Běijīng Dàxīng Guójì Jīchǎng',
    addressZh: '北京市大兴区榆垡镇苑景路',
    addressEn: 'Daxing District, Beijing (PKX)',
  },
  {
    id: 'shanghai-bund',
    cityEn: 'Shanghai',
    cityZh: '上海',
    nameEn: 'The Bund (Zhongshan East 1st Road)',
    nameZh: '上海外滩（中山东一路）',
    pinyin: 'Shànghǎi Wàitān (Zhōngshān Dōng Yī Lù)',
    addressZh: '上海市黄浦区中山东一路',
    addressEn: 'Zhongshan East 1st Rd, Huangpu District, Shanghai',
  },
  {
    id: 'shanghai-yu-garden',
    cityEn: 'Shanghai',
    cityZh: '上海',
    nameEn: 'Yu Garden (Yuyuan)',
    nameZh: '上海豫园',
    pinyin: 'Shànghǎi Yùyuán',
    addressZh: '上海市黄浦区福佑路168号',
    addressEn: '168 Fuyou Rd, Huangpu District, Shanghai',
  },
  {
    id: 'shanghai-pudong-airport',
    cityEn: 'Shanghai',
    cityZh: '上海',
    nameEn: 'Shanghai Pudong International Airport (PVG)',
    nameZh: '上海浦东国际机场（出发层）',
    pinyin: 'Shànghǎi Pǔdōng Guójì Jīchǎng',
    addressZh: '上海市浦东新区启航路300号',
    addressEn: '300 Qihang Rd, Pudong, Shanghai (PVG)',
  },
  {
    id: 'shanghai-hongqiao-station',
    cityEn: 'Shanghai',
    cityZh: '上海',
    nameEn: 'Shanghai Hongqiao Railway Station',
    nameZh: '上海虹桥火车站（出发层）',
    pinyin: 'Shànghǎi Hóngqiáo Huǒchēzhàn',
    addressZh: '上海市闵行区申贵路1500号',
    addressEn: '1500 Shengui Rd, Minhang District, Shanghai',
  },
  {
    id: 'guangzhou-canton-fair',
    cityEn: 'Guangzhou',
    cityZh: '广州',
    nameEn: 'Canton Fair Complex (Pazhou)',
    nameZh: '广交会展馆（琶洲展馆）',
    pinyin: 'Guǎngjiāohuì Zhǎnguǎn (Pázhōu)',
    addressZh: '广州市海珠区阅江中路380号',
    addressEn: '380 Yuejiang Middle Rd, Haizhu District, Guangzhou',
  },
  {
    id: 'guangzhou-baiyun-airport',
    cityEn: 'Guangzhou',
    cityZh: '广州',
    nameEn: 'Guangzhou Baiyun International Airport (CAN)',
    nameZh: '广州白云国际机场（出发层）',
    pinyin: 'Guǎngzhōu Báiyún Guójì Jīchǎng',
    addressZh: '广州市花都区空港大道',
    addressEn: 'Baiyun / Huadu District, Guangzhou (CAN)',
  },
  {
    id: 'chengdu-panda-base',
    cityEn: 'Chengdu',
    cityZh: '成都',
    nameEn: 'Chengdu Research Base of Giant Panda Breeding',
    nameZh: '成都大熊猫繁育研究基地（南大门）',
    pinyin: 'Chéngdū Dàxióngmāo Jīdì (Nán Dàmén)',
    addressZh: '成都市成华区外北熊猫大道1375号',
    addressEn: '1375 Panda Ave, Chenghua District, Chengdu',
  },
  {
    id: 'xian-muslim-quarter',
    cityEn: "Xi'an",
    cityZh: '西安',
    nameEn: "Xi'an Muslim Quarter (Huimin Street / Bell Tower)",
    nameZh: '西安回民街（钟鼓楼广场）',
    pinyin: "Xī'ān Huímínjiē (Zhōnggǔlóu Guǎngchǎng)",
    addressZh: '西安市莲湖区北院门',
    addressEn: "Beiyuanmen, Lianhu District, Xi'an",
  },
  {
    id: 'chongqing-hongyadong',
    cityEn: 'Chongqing',
    cityZh: '重庆',
    nameEn: 'Hongyadong & Jiefangbei',
    nameZh: '重庆洪崖洞（解放碑附近）',
    pinyin: 'Chóngqìng Hóngyádòng (Jiěfàngbēi)',
    addressZh: '重庆市渝中区嘉陵江滨江路88号',
    addressEn: '88 Jialingjiang Binjiang Rd, Yuzhong District, Chongqing',
  },
  {
    id: 'hangzhou-west-lake',
    cityEn: 'Hangzhou',
    cityZh: '杭州',
    nameEn: 'West Lake (Broken Bridge / Hubin)',
    nameZh: '杭州西湖（湖滨步行街）',
    pinyin: 'Hángzhōu Xīhú (Húbīn Bùxíngjiē)',
    addressZh: '杭州市上城区湖滨路',
    addressEn: 'Hubin Rd, Shangcheng District, Hangzhou',
  },
  {
    id: 'shenzhen-futian',
    cityEn: 'Shenzhen',
    cityZh: '深圳',
    nameEn: 'Shenzhen Futian High-Speed Rail Station',
    nameZh: '深圳福田高铁站',
    pinyin: 'Shēnzhèn Fútián Gāotiězhàn',
    addressZh: '深圳市福田区福华路与益田路交汇处',
    addressEn: 'Futian CBD, Shenzhen (connects to HK West Kowloon)',
  },
];

export const TAXI_PHRASE_OPTIONS: TaxiPhraseOption[] = [
  {
    id: 'meter',
    zh: '请打表，谢谢。',
    pinyin: 'Qǐng dǎbiǎo, xièxie.',
    en: 'Please use the meter, thank you.',
  },
  {
    id: 'receipt',
    zh: '下车时需要发票，谢谢。',
    pinyin: 'Xiàchē shí xūyào fāpiào, xièxie.',
    en: 'I need a receipt when we arrive, thank you.',
  },
  {
    id: 'drop-ahead',
    zh: '就在前面方便停车的地方停就可以，谢谢！',
    pinyin: 'Jiù zài qiánmiàn fāngbiàn tíngchē de dìfang tíng jiù kěyǐ, xièxie!',
    en: 'Anywhere convenient just ahead is fine to stop, thank you!',
  },
  {
    id: 'trunk',
    zh: '麻烦帮我开一下后备箱，我有行李。',
    pinyin: 'Máfán bāng wǒ kāi yíxià hòubèixiāng, wǒ yǒu xíngli.',
    en: 'Could you please open the trunk? I have luggage.',
  },
  {
    id: 'ac',
    zh: '麻烦开一下空调，谢谢。',
    pinyin: 'Máfán kāi yíxià kōngtiáo, xièxie.',
    en: 'Please turn on the air conditioning, thank you.',
  },
  {
    id: 'highway',
    zh: '可以走高速/快速路，过路费我来付，谢谢。',
    pinyin: 'Kěyǐ zǒu gāosù, guòlùfèi wǒ lái fù, xièxie.',
    en: 'Highway / expressway is fine — I will pay the tolls, thank you.',
  },
  {
    id: 'departures',
    zh: '请送我去出发层（落客区），谢谢。',
    pinyin: 'Qǐng sòng wǒ qù chūfācéng (luòkèqū), xièxie.',
    en: 'Please drop me at the Departures level, thank you.',
  },
];

// Compact 100-city search index types & helpers (backed by cities_places.snapshot.json)
export interface CompactTaxiPlace {
  readonly n: string; // name_en
  readonly z: string; // name_zh
  readonly a: string; // address_zh
  readonly c: 'h' | 'a' | 'l'; // hub | attraction | hotel/landmark
}

export interface CompactTaxiCityEntry {
  readonly s: string; // slug
  readonly e: string; // name_en
  readonly z: string; // name_zh
  readonly p: readonly CompactTaxiPlace[];
}

export function buildTaxiCityDirectory(
  cities: ReadonlyArray<{
    slug: string;
    name_en: string;
    name_zh: string;
    places: ReadonlyArray<{
      category: string;
      name_en: string;
      name_zh: string;
      address_zh?: string;
    }>;
  }>,
): CompactTaxiCityEntry[] {
  return cities.map((city) => {
    const hubs = city.places.filter((p) => p.category === 'hub' && p.name_zh);
    const attrs = city.places.filter((p) => p.category === 'attraction' && p.name_zh);
    const hotels = city.places.filter((p) => p.category === 'hotel' && p.name_zh);
    const combined = [...hubs.slice(0, 3), ...attrs.slice(0, 3)];
    const picks = (combined.length > 0 ? combined : hotels.slice(0, 3)).slice(0, 5);
    return {
      s: city.slug,
      e: city.name_en,
      z: city.name_zh,
      p: picks.map((p) => ({
        n: p.name_en,
        z: p.name_zh,
        a: p.address_zh || '',
        c: p.category === 'hub' ? 'h' : p.category === 'attraction' ? 'a' : 'l',
      })),
    };
  });
}

export interface TaxiCanvasBlock {
  id: 'lead' | 'dest' | 'pinyin' | 'addr' | 'ref' | 'phrases';
  font: string;
  fillStyle: string;
  lineHeight: number;
  startY: number;
  endY: number;
  lines: Array<{ text: string; y: number }>;
}

export interface TaxiCardCanvasLayout {
  canvasWidth: number;
  canvasHeight: number;
  headerHeight: number;
  paddingX: number;
  blocks: TaxiCanvasBlock[];
  footerY: number;
  footerFont: string;
  footerText: string;
}

function wrapTaxiLines(
  text: string,
  maxWidth: number,
  measureWidth: (sample: string) => number,
): string[][] {
  const out: string[][] = [];
  for (const para of text.split('\n')) {
    const lines: string[] = [];
    let current = '';
    for (const ch of Array.from(para)) {
      const candidate = current + ch;
      if (measureWidth(candidate) > maxWidth && current) {
        lines.push(current);
        current = ch;
      } else {
        current = candidate;
      }
    }
    if (current) lines.push(current);
    out.push(lines);
  }
  return out;
}

/**
 * Pure monotonic layout planner for 1080x1350 local Canvas PNG taxi card export.
 * Guarantees LTR Simplified Chinese layout with zero text overlap even on long addresses + 7 phrases.
 */
export function planTaxiCardCanvasLayout(
  card: TaxiCardModel,
  measureTextWidth: (text: string, font: string) => number,
): TaxiCardCanvasLayout {
  const canvasWidth = 1080;
  const headerHeight = 132;
  const paddingX = 64;
  const maxWidth = canvasWidth - paddingX * 2;
  const minHeight = 1350;
  const sectionGap = 28;
  const footerFont = '22px system-ui, -apple-system, sans-serif';
  const footerText = 'go2china.space · 100% browser-local Chinese driver show-card';

  const specs: Array<{
    id: TaxiCanvasBlock['id'];
    text: string;
    font: string;
    fillStyle: string;
    lineHeight: number;
  }> = [
    {
      id: 'lead',
      text: card.leadZh,
      font: 'bold 34px system-ui, -apple-system, sans-serif',
      fillStyle: '#6B5C6E',
      lineHeight: 48,
    },
    {
      id: 'dest',
      text: card.destinationZh,
      font: 'bold 58px system-ui, -apple-system, sans-serif',
      fillStyle: '#2C1F2F',
      lineHeight: 76,
    },
  ];

  if (card.pinyin) {
    specs.push({
      id: 'pinyin',
      text: card.pinyin,
      font: '28px system-ui, -apple-system, sans-serif',
      fillStyle: '#6B5C6E',
      lineHeight: 40,
    });
  }
  if (card.addressZh) {
    specs.push({
      id: 'addr',
      text: card.addressZh,
      font: 'bold 38px system-ui, -apple-system, sans-serif',
      fillStyle: '#463549',
      lineHeight: 54,
    });
  }
  if (card.referenceEn) {
    specs.push({
      id: 'ref',
      text: card.referenceEn,
      font: '26px system-ui, -apple-system, sans-serif',
      fillStyle: '#6B5C6E',
      lineHeight: 38,
    });
  }
  if (card.selectedPhrases.length) {
    specs.push({
      id: 'phrases',
      text: card.selectedPhrases.map((p) => `• ${p.zh}`).join('\n'),
      font: 'bold 30px system-ui, -apple-system, sans-serif',
      fillStyle: '#B83330',
      lineHeight: 44,
    });
  }

  let cursorY = headerHeight + 82;
  const blocks: TaxiCanvasBlock[] = [];

  for (const spec of specs) {
    if (!spec.text.trim()) continue;
    const paragraphs = wrapTaxiLines(spec.text, maxWidth, (s) => measureTextWidth(s, spec.font));
    const startY = cursorY;
    const lines: Array<{ text: string; y: number }> = [];
    const paraGap = Math.round(spec.lineHeight * 0.3);
    paragraphs.forEach((paraLines, idx) => {
      for (const line of paraLines) {
        lines.push({ text: line, y: cursorY });
        cursorY += spec.lineHeight;
      }
      if (idx < paragraphs.length - 1) cursorY += paraGap;
    });
    blocks.push({
      id: spec.id,
      font: spec.font,
      fillStyle: spec.fillStyle,
      lineHeight: spec.lineHeight,
      startY,
      endY: cursorY,
      lines,
    });
    cursorY += sectionGap;
  }

  const footerTopMargin = 48;
  const footerBottomPadding = 46;
  const canvasHeight = Math.max(minHeight, cursorY + footerTopMargin + footerBottomPadding);
  return {
    canvasWidth,
    canvasHeight,
    headerHeight,
    paddingX,
    blocks,
    footerY: canvasHeight - footerBottomPadding,
    footerFont,
    footerText,
  };
}

const ROOM_RE = /\b(?:room|rm|suite|apt|unit)\s*#?\s*\d{2,5}[a-z]?\b|\d{3,5}\s*(?:号房|房|室)/i;
const PHONE_RE = /(?:\+?\d{1,3}[\s-]?)?(?:1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}|\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4})/;
const PASSPORT_RE =
  /\b(?:passport|pnr|booking\s*(?:id|code|no)|confirmation)\s*[:#-]?\s*[a-z0-9]{5,14}\b|(?:护照|证件|订单)\s*(?:号|号码|编号)?\s*[:：#-]?\s*[a-z0-9]{5,14}\b|\b[a-z]{1,2}\d{7,8}\b/i;
const EMAIL_RE = /\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b/i;

export function detectTaxiCardPii(texts: string[]): TaxiPiiWarning[] {
  const joined = texts.filter(Boolean).join(' ').trim();
  if (!joined) return [];
  const warnings: TaxiPiiWarning[] = [];
  const checks: Array<[TaxiPiiWarning['kind'], RegExp]> = [
    ['room_number', ROOM_RE],
    ['phone_number', PHONE_RE],
    ['passport_or_id', PASSPORT_RE],
    ['email', EMAIL_RE],
  ];
  for (const [kind, regex] of checks) {
    const m = joined.match(regex);
    if (m) {
      warnings.push({ kind, matchPreview: m[0].slice(0, 24) });
    }
  }
  return warnings;
}

export function buildTaxiCard(input: {
  destinationZh: string;
  pinyin?: string;
  addressZh?: string;
  referenceEn?: string;
  phraseIds?: string[];
}): TaxiCardModel {
  const destinationZh = (input.destinationZh || '').trim().slice(0, 120);
  const pinyin = (input.pinyin || '').trim().slice(0, 160);
  const addressZh = (input.addressZh || '').trim().slice(0, 180);
  const referenceEn = (input.referenceEn || '').trim().slice(0, 140);
  const selectedIds = new Set(input.phraseIds || []);
  const selectedPhrases = TAXI_PHRASE_OPTIONS.filter((p) => selectedIds.has(p.id));
  const piiWarnings = detectTaxiCardPii([destinationZh, pinyin, addressZh, referenceEn]);

  return {
    valid: destinationZh.length > 0,
    destinationZh,
    pinyin,
    addressZh,
    referenceEn,
    leadZh: TAXI_LEAD_ZH,
    leadPinyin: TAXI_LEAD_PINYIN,
    selectedPhrases,
    piiWarnings,
  };
}
