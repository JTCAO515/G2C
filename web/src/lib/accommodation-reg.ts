// T09: China 24-Hour Hotel & Police Accommodation Registration Checker (Exit & Entry Law Art. 39 & 76).
// Pure deterministic TypeScript module (zero DOM, zero network, zero PII upload).
// Grounded strictly in web/src/data/facts/domains/policies-and-safety.snapshot.json,
// living-and-expat-ops.snapshot.json, and services-and-channels.snapshot.json.

export type AccommodationStayType =
  | 'licensed_hotel'
  | 'friends_family'
  | 'private_rental_homestay';

export type AccommodationCityKey =
  | 'beijing'
  | 'shanghai'
  | 'guangzhou'
  | 'shenzhen'
  | 'hangzhou'
  | 'chengdu'
  | 'other_mainland';

export interface AccommodationRegInput {
  stayType: AccommodationStayType;
  city: AccommodationCityKey;
  arrivalDateIso?: string;
  arrivalTimeLocal?: string; // HH:MM Beijing time (CST, UTC+8)
  changedPassportOrAddress: boolean;
}

export interface OfficialPortalLink {
  readonly id: string;
  readonly url: string;
  readonly kind: 'national' | 'municipal' | 'guide';
}

export type AccommodationVerdictStatus =
  | 'hotel_auto_registered'
  | 'hotel_request_receipt'
  | 'mandatory_24h_register';

export interface AccommodationRegResult {
  readonly status: AccommodationVerdictStatus;
  readonly tone: 'ok' | 'info' | 'warn';
  readonly mustSelfOrHostRegisterWithin24h: boolean;
  readonly statutoryMaxFineCny: 2000;
  readonly legalBasisArticle: 'Articles 39 & 76';
  readonly reRegisterTrigger: boolean;
  readonly askHomestayTypeNote: boolean;
  readonly deadlineUtcMs: number | null;
  readonly deadlineCstIso: string | null;
  readonly deadlineCstTime: string | null;
  readonly portals: readonly OfficialPortalLink[];
  readonly documentKeys: readonly ('passport_entry' | 'host_id' | 'property_or_lease' | 'police_fallback')[];
}

export const ACCOMMODATION_CITIES: readonly AccommodationCityKey[] = Object.freeze([
  'beijing',
  'shanghai',
  'guangzhou',
  'shenzhen',
  'hangzhou',
  'chengdu',
  'other_mainland',
]);

export const ACCOMMODATION_S1_URLS = Object.freeze({
  niaNationalPortal: 'https://s.nia.gov.cn/',
  niaArt39Rule: 'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html',
  govCnVisitChina2026:
    'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html',
  niaOnlineOverview: 'https://en.nia.gov.cn/n147413/c196926/content.html',
  niaNationwide2026Sep: 'https://www.nia.gov.cn/n897453/c1806111/content.html',
  beijingPortal: 'https://zwfw.gaj.beijing.gov.cn/zsdj/zsdj-q/',
  beijingGuide: 'https://english.beijing.gov.cn/latest/news/202401/t20240122_3542279.html',
  shanghaiGuide:
    'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html',
  guangzhouGuide: 'https://www.gz.gov.cn/gz12345/kmInterfGov/kmPointDetail?id=140293',
  shenzhenGuide: 'https://www.szpsq.gov.cn/english/Life/Accommodation/content/post_11234794.html',
  hangzhouGuide: 'https://www.hzzx.gov.cn/cshz/content/2023-01/09/content_8443860.htm',
  chengduNiaGuide: 'https://www.nia.gov.cn/n741440/n741577/c1771613/content.html',
} as const);

export const CITY_OFFICIAL_PORTALS: Readonly<Record<AccommodationCityKey, readonly OfficialPortalLink[]>> =
  Object.freeze({
    beijing: [
      { id: 'beijing_psb', url: ACCOMMODATION_S1_URLS.beijingPortal, kind: 'municipal' },
      { id: 'beijing_guide', url: ACCOMMODATION_S1_URLS.beijingGuide, kind: 'guide' },
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
    ],
    shanghai: [
      { id: 'shanghai_suishenban', url: ACCOMMODATION_S1_URLS.shanghaiGuide, kind: 'municipal' },
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
    ],
    guangzhou: [
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
      { id: 'guangzhou_12345', url: ACCOMMODATION_S1_URLS.guangzhouGuide, kind: 'municipal' },
    ],
    shenzhen: [
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
      { id: 'shenzhen_psq', url: ACCOMMODATION_S1_URLS.shenzhenGuide, kind: 'municipal' },
    ],
    hangzhou: [
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
      { id: 'hangzhou_zheliban', url: ACCOMMODATION_S1_URLS.hangzhouGuide, kind: 'municipal' },
    ],
    chengdu: [
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
      { id: 'chengdu_nia', url: ACCOMMODATION_S1_URLS.chengduNiaGuide, kind: 'guide' },
    ],
    other_mainland: [
      { id: 'nia_national', url: ACCOMMODATION_S1_URLS.niaNationalPortal, kind: 'national' },
      { id: 'nia_overview', url: ACCOMMODATION_S1_URLS.niaOnlineOverview, kind: 'guide' },
    ],
  });

// Pure Simplified Chinese BrightFace show-cards (always rendered inside .showcard-zh-lock dir="ltr").
export const ACCOMMODATION_SHOWCARDS = Object.freeze({
  policeDesk: {
    zh: '您好，我是外籍旅客，今天刚抵达本住址，需要办理 24 小时境外人员临时住宿登记，谢谢您的帮助。',
    pinyin:
      'Nín hǎo, wǒ shì wàijí lǚkè, jīntiān gāng dǐdá běn zhùzhǐ, xūyào bànlǐ 24 xiǎoshí jìngwài rényuán línshí zhùsù dēngjì, xièxie nín de bāngzhù.',
  },
  hotelOrHost: {
    zh: '您好，请问我入住这里是否由您按旅馆报送境外人员住宿登记？如需通过「移民局12367」办理，请协助提供房屋地址与留宿人证件信息，谢谢。',
    pinyin:
      'Nín hǎo, qǐngwèn wǒ rùzhù zhèlǐ shìfǒu yóu nín àn lǚguǎn bàosòng jìngwài rényuán zhùsù dēngjì? Rú xū tōngguò "Yímínjú 12367" bànlǐ, qǐng xiézhù tígōng fángwū dìzhǐ yǔ liúsùrén zhèngjiàn xìnxī, xièxie.',
  },
} as const);

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const TIME_RE = /^([01]\d|2[0-3]):([0-5]\d)$/;

export function compute24hDeadlineCst(
  arrivalDateIso?: string,
  arrivalTimeLocal?: string,
): { deadlineUtcMs: number | null; deadlineCstIso: string | null; deadlineCstTime: string | null } {
  const mDate = DATE_RE.exec((arrivalDateIso || '').trim());
  if (!mDate) return { deadlineUtcMs: null, deadlineCstIso: null, deadlineCstTime: null };

  const year = Number(mDate[1]);
  const month = Number(mDate[2]);
  const day = Number(mDate[3]);
  const probe = new Date(Date.UTC(year, month - 1, day));
  if (
    probe.getUTCFullYear() !== year ||
    probe.getUTCMonth() !== month - 1 ||
    probe.getUTCDate() !== day
  ) {
    return { deadlineUtcMs: null, deadlineCstIso: null, deadlineCstTime: null };
  }

  const mTime = TIME_RE.exec((arrivalTimeLocal || '').trim());
  const hh = mTime ? Number(mTime[1]) : 18;
  const mm = mTime ? Number(mTime[2]) : 0;

  // Arrival in CST (UTC+8) -> add exactly 24 hours (86,400,000 ms)
  const arrivalUtcMs = Date.UTC(year, month - 1, day, hh - 8, mm, 0);
  const deadlineUtcMs = arrivalUtcMs + 24 * 60 * 60 * 1000;

  // Convert back to CST wall-clock ISO date + HH:MM
  const cstDate = new Date(deadlineUtcMs + 8 * 60 * 60 * 1000);
  const dy = cstDate.getUTCFullYear();
  const dmo = String(cstDate.getUTCMonth() + 1).padStart(2, '0');
  const dda = String(cstDate.getUTCDate()).padStart(2, '0');
  const dhh = String(cstDate.getUTCHours()).padStart(2, '0');
  const dmm = String(cstDate.getUTCMinutes()).padStart(2, '0');

  return {
    deadlineUtcMs,
    deadlineCstIso: `${dy}-${dmo}-${dda}`,
    deadlineCstTime: `${dhh}:${dmm}`,
  };
}

export function evaluateAccommodationRegistration(
  input: AccommodationRegInput,
): AccommodationRegResult {
  const city: AccommodationCityKey = ACCOMMODATION_CITIES.includes(input.city)
    ? input.city
    : 'other_mainland';
  const portals = CITY_OFFICIAL_PORTALS[city];
  const { deadlineUtcMs, deadlineCstIso, deadlineCstTime } = compute24hDeadlineCst(
    input.arrivalDateIso,
    input.arrivalTimeLocal,
  );

  if (input.stayType === 'licensed_hotel') {
    const needsReceipt = Boolean(input.changedPassportOrAddress);
    return {
      status: needsReceipt ? 'hotel_request_receipt' : 'hotel_auto_registered',
      tone: needsReceipt ? 'info' : 'ok',
      mustSelfOrHostRegisterWithin24h: false,
      statutoryMaxFineCny: 2000,
      legalBasisArticle: 'Articles 39 & 76',
      reRegisterTrigger: needsReceipt,
      askHomestayTypeNote: false,
      deadlineUtcMs: null,
      deadlineCstIso: null,
      deadlineCstTime: null,
      portals,
      documentKeys: ['passport_entry'],
    };
  }

  return {
    status: 'mandatory_24h_register',
    tone: 'warn',
    mustSelfOrHostRegisterWithin24h: true,
    statutoryMaxFineCny: 2000,
    legalBasisArticle: 'Articles 39 & 76',
    reRegisterTrigger: Boolean(input.changedPassportOrAddress),
    askHomestayTypeNote: input.stayType === 'private_rental_homestay',
    deadlineUtcMs,
    deadlineCstIso,
    deadlineCstTime,
    portals,
    documentKeys: ['passport_entry', 'host_id', 'property_or_lease', 'police_fallback'],
  };
}
