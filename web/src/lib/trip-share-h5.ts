// Build 113-B (#2969): Login-free interactive trip share H5 engine (`go2china.space/t/{short_id}`).
// Pure zero-dependency TypeScript (compatible with Node native type-stripping and Astro SSR).
// Features:
//   1. Unified NFKC + Default_Ignorable/CGJ/VS strip + Cyrillic/Greek homoglyph fold + compact zero-PII firewall
//      with strict snake_case key-boundary matching (zero false positives on hotel_name/panel_id/company/span_days).
//   2. Login-free interactive calendar view (UTC ISO date arithmetic, unique day_index check & sanitized votes).
//   3. Offline schematic / aspect-projected interactive SVG map timeline (ZERO paid map APIs, ZERO fabricated GPS).
//   4. One-click app clone deep link (`go2china://trip/clone?...`) + Universal Link fallback with `lang`/`day` parity.
//   5. Positive-allowlist Pure Simplified Chinese BrightFace stop driver card (single greeting + single thank-you).
//   6. Full 8-language (+ Arabic RTL web) UI copy with zero unsafe DOM sinks.

export const H5_SHORT_ID_RE = /^[a-z0-9]{10,16}$/;
export const H5_REF_TOKEN_RE = /^[a-f0-9]{8,32}$/;
export const H5_CITY_KEY_RE = /^CN_[0-9]{6}$/;
export const H5_ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
export const H5_TIME_SLOT_RE = /^[A-Za-z0-9:\-\s–—]{1,32}$/;

export type TripShareAppLocale = 'en' | 'zh' | 'fr' | 'ja' | 'ru' | 'es' | 'ko' | 'de';
export type TripShareWebLocale = TripShareAppLocale | 'ar';
export type TimePeriodBucket = 'morning' | 'afternoon' | 'evening' | 'flexible';

export const SUPPORTED_APP_LOCALES: readonly TripShareAppLocale[] = [
  'en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de',
];
export const SUPPORTED_WEB_LOCALES: readonly TripShareWebLocale[] = [
  'en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de', 'ar',
];

// P0-1: Strict token-boundary ASCII forbidden key regex (aligned with backend pii_guard.py).
// Never false-positives on `hotel_name`, `hotel_address_zh`, `panel_id`, `company`, `span_days`.
const FORBIDDEN_H5_ASCII_KEY_RE = /(?:^|[_. \t-])(?:passport(?:_(?:no|number|id))?|travel_document_no|id_card|id_number|national_id|resident_id|ssn|iban|phone(?:_number)?|mobile(?:_number)?|tel(?:ephone)?|whatsapp|wechat|wxid|email(?:_address)?|mail|room(?:_(?:no|number))?|rm|suite|floor_room|guest_name|traveler_name|traveller_name|passenger_name|companion_name|holder_name|full_name|first_name|last_name|surname|given_name|pnr|booking_(?:ref|code|no|number)|confirmation_(?:code|no|number)|reservation_(?:code|no|number)|record_locator|eticket|ticket_no|flight_booking|order_(?:id|no|number)|allerg(?:y|ic|ies|en)|dietary|halal|kosher|vegan|vegetarian|gluten|celiac|lactose|medical|medication|medicine|health|diagnosis|insulin|pregnant|asthma|diabetes|memory|memories|private_note|personal_note|dob|date_of_birth|birth_(?:date|day|year|month)|birthday|card_number|primary_account_number|credit_card|debit_card|pan|cvv2?|cvc2?|security_code|bank_account|amount_paid|price_paid)(?:$|[_. \t-])/i;

const FORBIDDEN_H5_CJK_KEY_TOKENS: readonly string[] = [
  '房号', '房间号', '客房号', '套房号',
  '订单号', '订单编号', '预订号', '预订确认号', '确认码',
  '护照', '身份证', '手机', '电话', '微信', '邮箱',
  '过敏', '病史', '用药', '忌口', '清真', '乳糖', '哮喘', '糖尿病', '麸质',
  '入住人', '姓名',
];

const HOMOGLYPH_MAP: Readonly<Record<string, string>> = {
  // Cyrillic -> Latin
  '\u0410': 'A', '\u0412': 'B', '\u0421': 'C', '\u0415': 'E', '\u041D': 'H',
  '\u0406': 'I', '\u0408': 'J', '\u041A': 'K', '\u041C': 'M', '\u041E': 'O',
  '\u0420': 'P', '\u0405': 'S', '\u0422': 'T', '\u0425': 'X', '\u0423': 'Y',
  '\u0430': 'a', '\u0441': 'c', '\u0435': 'e', '\u0456': 'i', '\u0458': 'j',
  '\u043A': 'k', '\u043C': 'm', '\u043E': 'o', '\u0440': 'p', '\u0455': 's',
  '\u0442': 't', '\u0445': 'x', '\u0443': 'y',
  // Greek -> Latin
  '\u0391': 'A', '\u0392': 'B', '\u0395': 'E', '\u0396': 'Z', '\u0397': 'H',
  '\u0399': 'I', '\u039A': 'K', '\u039C': 'M', '\u039D': 'N', '\u039F': 'O',
  '\u03A1': 'P', '\u03A4': 'T', '\u03A5': 'Y', '\u03A7': 'X',
  '\u03B1': 'a', '\u03B5': 'e', '\u03B9': 'i', '\u03BA': 'k', '\u03BD': 'v',
  '\u03BF': 'o', '\u03C1': 'p', '\u03C4': 't', '\u03C5': 'u', '\u03C7': 'x',
};

const IGNORABLE_STRIP_RE = /[\p{Cf}\u00AD\u034F\u061C\u115F\u1160\u17B4\u17B5\u180B-\u180F\u200B-\u200F\u202A-\u202E\u2060-\u206F\u3164\uFE00-\uFE0F\uFEFF\uFFA0\uFFF0-\uFFF8\u{E0000}-\u{E0FFF}]/gu;

const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const CN_ID_RE = /(?<![0-9])[1-8][0-9]{5}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9A-Za-z])/;
const CN_MOBILE_RE = /(?<!\d)(?:\+?86[\s.-]?)?1[3-9]\d(?:[\s.-]?\d{4}){2}(?!\d)/;
const INTL_PHONE_RE = /(?:(?<!\+)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w)|(?<!\w)00\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w))/;
const INTL_COMPACT_PHONE_RE = /(?:(?<!\+)\+[1-9]\d{6,}|(?<!\w)00[1-9]\d{6,14}(?!\d))/;
const US_PHONE_RE = /(?<!\d)(?:\(\d{3}\)\s*|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?!\d)/;
const ROOM_RE = /(?:(?<![A-Za-z0-9])(?:room|rm|suite|ste|apt|apartment|unit|chambre|habitaci[oó]n|hab|cuarto|zimmer|wohnung)(?:\b\.?\s*(?:no\b\.?|nr\b\.?|num(?:ber)?\b|#)?\s*[:=#：-]?\s*[A-Z]?-?\d{1,5}(?:-\d{1,4})?[A-Z]?|\d{1,5}(?:-\d{1,4})?[A-Z]?)(?![A-Za-z0-9])|(?<![0-9A-Za-z])\d{1,5}[A-Z]?\s*(?:room|rm|suite|ste|zimmer|chambre)\b|(?:房号|房间号|客房号|套房号|房间|客房|客室番号?|号室|객실\s*(?:번호)?|호실|комната|номер)\s*(?:为|是|no\b\.?|nr\b\.?|#|号(?:码)?|番号|번호)?\s*[:=#：-]?\s*[A-Z]?-?\d{1,5}[A-Z]?|(?<![0-9A-Za-z])(?:[A-Z]?\d{1,3})\s*(?:(?:楼|层)\s*[-#]?\s*(?:[A-Z]?\d{1,5}[A-Z]?\s*(?:室|房|号房|号室)|\d{2,5}[A-Z]?)|F(?:\s+|[-#])[A-Z]?\d{1,5}[A-Z]?(?:\s*(?:室|房|号房|号室))?)(?![0-9A-Za-z])|(?<![0-9A-Za-z])\d{2,5}[A-Z]?\s*(?:号房|房|室|号室|호실?)(?![0-9A-Za-z])|(?<![A-Za-z0-9])#\s*\d{3,5}[A-Za-z]?(?![A-Za-z0-9]))/i;
// Tightened PNR/Booking/Order regex: catches Booking/Order/Confirmation No., Booking #, PNR -, 订单编号, 预订确认号
// without false-positiving on plain prose like "official booking code".
const PNR_DIGIT_OR_SEP_RE = /(?:\b(?:pnr\b|record\s*locator\b|e-?ticket\b|(?:booking|confirmation|reservation|order)\b(?:\s*(?:ref\b|code\b|no\b\.?|nr\b\.?|number\b|id\b|#))?)|预订确认号|订单编号|订单号|预订编号|预订号|预定号|确认号|确认码)\s*(?:(?:[:=#：]|(?:\s*-\s+)|(?:\s+#\s*))\s*(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,24}|(?:\s+)(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,24})/i;
const PNR_ALPHA_CODE_RE = /(?:\b(?:PNR\b|pnr\b|Pnr\b|(?:Booking|booking|Confirmation|confirmation|Reservation|reservation|Order|order)\b(?:\s*(?:Ref\b|ref\b|Code\b|code\b|No\b\.?|no\b\.?|#))?)|预订确认号|订单编号|订单号|确认码)\s*(?:(?:[:=#：]|(?:\s*-\s+)|(?:\s+#\s*))\s*[A-Z]{5,10}\b|(?:\s+)[A-Z]{6}\b)/;
const PASSPORT_LABELED_RE = /(?:\b(?:passport|passeport|reisepass|passnummer|pasaporte)\b|护照(?:号|号码)?|パスポート|여권|паспорт)\s*(?:no\.?|nr\.?|number|#)?\s*[:=#：-]?\s*(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{6,12}/i;
const PASSPORT_UNLABELED_RE = /(?<![A-Za-z0-9])(?:[A-Z][0-9]{8}|[A-Z]{2}[0-9]{7}|(?=[A-Z0-9]*[G-Z])(?=(?:[A-Z0-9]*\d){4})[A-Z][A-Z0-9]{7,8})(?![A-Za-z0-9])/;
const IBAN_RE = /(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?=(?:[A-Z0-9]*\d){4})[A-Z0-9]{11,30}(?![A-Za-z0-9])/i;
const CVV_RE = /(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：-]?\s*\d{3,4}\b/i;
const GUEST_LABEL_RE = /\b(?:guest|passenger|traveler|traveller|holder|booked\s+by|name)\s*[:：=]\s*[A-Za-z\u4e00-\u9fff]{2,32}(?:\s+[A-Za-z\u4e00-\u9fff]{1,32})?/i;
const GUEST_ZH_OR_HONORIFIC_RE = /(?:(?:入住人|旅客姓名|乘客姓名|客人姓名|姓名)\s*[:：=]\s*[\u4e00-\u9fffA-Za-z\s]{2,24}|\b(?:Mr|Mrs|Ms|Miss|Dr|MR|MRS|MS|MISS|DR)\.?\s+(?:[A-Z][a-z]{1,24}|[A-Z]{2,24})\s+(?:[A-Z][a-z]{1,24}|[A-Z]{2,24})\b)/;
const ALLERGY_MED_RE = /(?:\b(?:allerg(?:y|ic|ies|en)|anaphyla\w*|epipen|peanut\s*allerg\w*|shellfish\s*allerg\w*|nut[- ]?free|gluten[- ]?free|celiac|coeliac|lactose\s*intoleran\w*|halal|kosher|penicillin|insulin|diabetes|diabetic|asthma|prescription|pregnant)\b|过敏|花生过敏|海鲜过敏|清真|乳糖不耐受|哮喘|糖尿病|麸质|青霉素|胰岛素|处方药|病史|孕妇|忌口)/i;
const CARD_CANDIDATE_RE = /(?<!\d)(?:\d[\s-]?){13,19}(?!\d)/g;

// P0-4: Strict Positive Character Allowlist for Pure Simplified Chinese BrightFace.
const HAN_RE = /[\u4E00-\u9FFF]/;
const BRIGHTFACE_POSITIVE_ALLOWLIST_RE = /^[\u4E00-\u9FFF0-9，。、：；！？（）《》「」『』【】“”‘’—…·～ \n\u3000]+$/;

export interface TripShareH5Stop {
  stop_index: number;
  place_id: string | null;
  name_en: string;
  name_zh: string | null;
  area_label: string | null;
  category: string;
  time_slot: string | null;
  public_address_zh: string | null;
  official_only: boolean;
  official_booking_rule: string | null;
  notes_public: string | null;
  /** Optional caller-supplied verified public POI coordinate (never fabricated). */
  lat: number | null;
  lng: number | null;
}

export interface TripShareH5Day {
  day_index: number;
  city_label: string | null;
  theme: string | null;
  stops: TripShareH5Stop[];
}

export interface TripShareH5Trip {
  schema: 'G2C-trip-share.1';
  title: string;
  locale: TripShareAppLocale;
  city_keys: string[];
  days_count: number;
  days: TripShareH5Day[];
  privacy_policy: 'strict_allowlist_zero_pii';
}

export interface TripShareH5Snapshot {
  short_id: string;
  sharer_ref_token?: string | null;
  noindex?: boolean;
  view_count?: number;
  votes?: Record<string, { upvote: number; swap: number }>;
  trip: TripShareH5Trip;
}

export interface BrightFaceStopDriverCard {
  greetingZh: string;
  mainZh: string;
  addressZh: string;
  closingZh: string;
  fullTextZh: string;
}

export interface InteractiveCalendarDay {
  dayIndex: number;
  isoDate: string | null;
  weekdayIndex: number | null;
  cityLabel: string | null;
  theme: string | null;
  stopCount: number;
  officialOnlyCount: number;
  taxiCardCount: number;
  periodCounts: Record<TimePeriodBucket, number>;
  stops: Array<TripShareH5Stop & { period: TimePeriodBucket; slotKey: string }>;
}

export interface MapTimelineNode {
  id: string;
  sequence: number;
  dayIndex: number;
  stopIndex: number;
  slotKey: string;
  nameEn: string;
  nameZh: string | null;
  cityLabel: string | null;
  areaLabel: string | null;
  timeSlot: string | null;
  period: TimePeriodBucket;
  officialOnly: boolean;
  x: number;
  y: number;
  coordinateSource: 'public_poi_projected' | 'schematic_order';
  brightFaceDriverCard: BrightFaceStopDriverCard | null;
}

export interface MapTimelineLeg {
  id: string;
  fromNodeId: string;
  toNodeId: string;
  fromX: number;
  fromY: number;
  toX: number;
  toY: number;
  sameDay: boolean;
  dayIndex: number;
}

export interface MapTimelineViewModel {
  selectedDay: number | 'all';
  coordinateMode: 'public_poi_projected' | 'schematic_order';
  nodes: MapTimelineNode[];
  legs: MapTimelineLeg[];
  polylinePoints: string;
}

export interface TripCloneLinks {
  shortId: string;
  appSchemeUrl: string;
  universalLinkUrl: string;
}

export interface TripShareH5UiCopy {
  dir: 'ltr' | 'rtl';
  htmlLang: string;
  zeroPiiBadge: string;
  loginFreeNote: string;
  allDaysLabel: string;
  dayPrefix: string;
  calendarHeading: string;
  mapTimelineHeading: string;
  cloneAppCta: string;
  cloneWebFallbackCta: string;
  showDriverCardLabel: string;
  voteKeepLabel: string;
  voteSwapLabel: string;
  officialOnlyLabel: string;
  closeLabel: string;
  driverModalPrompt: string;
  schematicMapNote: string;
  stopsSuffix: string;
}

export const TRIP_SHARE_H5_COPY: Readonly<Record<TripShareWebLocale, TripShareH5UiCopy>> = {
  en: {
    dir: 'ltr',
    htmlLang: 'en',
    zeroPiiBadge: 'Login-Free · Strict Zero-PII Allowlist',
    loginFreeNote: 'Browse, switch days, inspect the route map, or vote with zero login. Room numbers, PNRs, passports, personal phones, emails, and dietary notes are never exported.',
    allDaysLabel: 'All Days',
    dayPrefix: 'Day',
    calendarHeading: 'Interactive Day Calendar',
    mapTimelineHeading: 'Route Map Timeline',
    cloneAppCta: 'One-Click Clone in Go2China App',
    cloneWebFallbackCta: 'Universal Link Fallback',
    showDriverCardLabel: 'Chinese Driver Card',
    voteKeepLabel: 'Keep',
    voteSwapLabel: 'Swap',
    officialOnlyLabel: 'Official channel only',
    closeLabel: 'Close',
    driverModalPrompt: 'Show to driver (Simplified Chinese)',
    schematicMapNote: 'Offline route order diagram (zero external tracking)',
    stopsSuffix: 'stops',
  },
  zh: {
    dir: 'ltr',
    htmlLang: 'zh-Hans',
    zeroPiiBadge: '免登录互动 · 零隐私白名单',
    loginFreeNote: '无需登录即可浏览日历、查看路线时间轴和投票。房号、订单号、护照、个人手机号、邮箱和饮食过敏记录绝不导出。',
    allDaysLabel: '全部日程',
    dayPrefix: '第',
    calendarHeading: '互动行程日历',
    mapTimelineHeading: '路线地图时间轴',
    cloneAppCta: '一键克隆到 Go2China App',
    cloneWebFallbackCta: '通用链接回退入口',
    showDriverCardLabel: '纯中文打车卡',
    voteKeepLabel: '保留',
    voteSwapLabel: '建议替换',
    officialOnlyLabel: '仅官方渠道预约',
    closeLabel: '关闭',
    driverModalPrompt: '直接给司机看（纯简体中文）',
    schematicMapNote: '离线路线顺序示意（零第三方追踪）',
    stopsSuffix: '站',
  },
  fr: {
    dir: 'ltr',
    htmlLang: 'fr-FR',
    zeroPiiBadge: 'Sans connexion · Liste blanche zéro PII',
    loginFreeNote: 'Consultez le calendrier, la chronologie et votez sans compte. Chambres, PNR, passeports, téléphones, e-mails et allergies ne sont jamais exportés.',
    allDaysLabel: 'Tous les jours',
    dayPrefix: 'Jour',
    calendarHeading: 'Calendrier interactif',
    mapTimelineHeading: 'Chronologie de l’itinéraire',
    cloneAppCta: 'Cloner dans l’app Go2China',
    cloneWebFallbackCta: 'Lien universel',
    showDriverCardLabel: 'Carte chauffeur (chinois)',
    voteKeepLabel: 'Garder',
    voteSwapLabel: 'Remplacer',
    officialOnlyLabel: 'Canal officiel uniquement',
    closeLabel: 'Fermer',
    driverModalPrompt: 'Montrer au chauffeur (chinois simplifié)',
    schematicMapNote: 'Schéma d’ordre hors ligne (zéro pistage)',
    stopsSuffix: 'étapes',
  },
  ja: {
    dir: 'ltr',
    htmlLang: 'ja-JP',
    zeroPiiBadge: 'ログイン不要・個人情報ゼロ',
    loginFreeNote: 'ログインなしで日程表・ルート年表の閲覧や投票が可能です。部屋番号・予約番号・パスポート・電話・メール・アレルギー情報は含まれません。',
    allDaysLabel: '全日程',
    dayPrefix: 'Day',
    calendarHeading: 'インタラクティブ日程カレンダー',
    mapTimelineHeading: 'ルートマップ・タイムライン',
    cloneAppCta: 'Go2Chinaアプリへワンクリック複製',
    cloneWebFallbackCta: 'ユニバーサルリンク',
    showDriverCardLabel: '中国語タクシーカード',
    voteKeepLabel: '賛成',
    voteSwapLabel: '変更提案',
    officialOnlyLabel: '公式予約のみ',
    closeLabel: '閉じる',
    driverModalPrompt: '運転手に見せる画面（簡体字中国語）',
    schematicMapNote: 'オフライン順路マップ（外部追跡なし）',
    stopsSuffix: 'スポット',
  },
  ru: {
    dir: 'ltr',
    htmlLang: 'ru-RU',
    zeroPiiBadge: 'Без входа · Ноль личных данных',
    loginFreeNote: 'Открывайте календарь, карту маршрута и голосуйте без регистрации. Номера комнат, PNR, паспорта, телефоны, e-mail и аллергии не экспортируются.',
    allDaysLabel: 'Все дни',
    dayPrefix: 'День',
    calendarHeading: 'Интерактивный календарь',
    mapTimelineHeading: 'Лента маршрута на карте',
    cloneAppCta: 'Клонировать в Go2China App',
    cloneWebFallbackCta: 'Универсальная ссылка',
    showDriverCardLabel: 'Карточка для такси (кит.)',
    voteKeepLabel: 'Оставить',
    voteSwapLabel: 'Заменить',
    officialOnlyLabel: 'Только официальный канал',
    closeLabel: 'Закрыть',
    driverModalPrompt: 'Покажите водителю (упрощ. китайский)',
    schematicMapNote: 'Офлайн-схема порядка остановок (без трекинга)',
    stopsSuffix: 'точек',
  },
  es: {
    dir: 'ltr',
    htmlLang: 'es',
    zeroPiiBadge: 'Sin registro · Lista blanca cero PII',
    loginFreeNote: 'Explora el calendario, el mapa cronológico y vota sin iniciar sesión. Habitaciones, PNR, pasaportes, teléfonos, correos y alergias nunca se exportan.',
    allDaysLabel: 'Todos los días',
    dayPrefix: 'Día',
    calendarHeading: 'Calendario interactivo',
    mapTimelineHeading: 'Línea temporal del mapa',
    cloneAppCta: 'Clonar en la app Go2China',
    cloneWebFallbackCta: 'Enlace universal',
    showDriverCardLabel: 'Tarjeta para taxista (chino)',
    voteKeepLabel: 'Mantener',
    voteSwapLabel: 'Cambiar',
    officialOnlyLabel: 'Solo canal oficial',
    closeLabel: 'Cerrar',
    driverModalPrompt: 'Mostrar al taxista (chino simplificado)',
    schematicMapNote: 'Diagrama de ruta sin conexión (cero rastreo)',
    stopsSuffix: 'paradas',
  },
  ko: {
    dir: 'ltr',
    htmlLang: 'ko-KR',
    zeroPiiBadge: '로그인 불필요 · 개인정보 제로',
    loginFreeNote: '로그인 없이 일정 캘린더, 지도 타임라인을 보고 투표할 수 있습니다. 객실번호, 예약번호, 여권, 전화, 이메일, 알레르기 메모는 절대 포함되지 않습니다.',
    allDaysLabel: '전체 일정',
    dayPrefix: 'Day',
    calendarHeading: '인터랙티브 일정 캘린더',
    mapTimelineHeading: '루트 지도 타임라인',
    cloneAppCta: 'Go2China 앱으로 원클릭 복제',
    cloneWebFallbackCta: '유니버설 링크',
    showDriverCardLabel: '중국어 택시 카드',
    voteKeepLabel: '유지',
    voteSwapLabel: '교체 제안',
    officialOnlyLabel: '공식 채널 전용',
    closeLabel: '닫기',
    driverModalPrompt: '기사님께 보여주세요 (중국어 간체)',
    schematicMapNote: '오프라인 순서 노선도 (외부 추적 없음)',
    stopsSuffix: '곳',
  },
  de: {
    dir: 'ltr',
    htmlLang: 'de-DE',
    zeroPiiBadge: 'Ohne Login · Strikt ohne PII',
    loginFreeNote: 'Kalender ansehen, Routen-Zeitachse prüfen und ohne Konto abstimmen. Zimmernummern, PNRs, Pässe, Telefone, E-Mails und Allergien werden nie exportiert.',
    allDaysLabel: 'Alle Tage',
    dayPrefix: 'Tag',
    calendarHeading: 'Interaktiver Tageskalender',
    mapTimelineHeading: 'Routenkarte & Zeitachse',
    cloneAppCta: 'Mit 1 Klick in Go2China App klonen',
    cloneWebFallbackCta: 'Universal-Link-Fallback',
    showDriverCardLabel: 'Chinesische Taxikarte',
    voteKeepLabel: 'Behalten',
    voteSwapLabel: 'Tauschen',
    officialOnlyLabel: 'Nur offizieller Kanal',
    closeLabel: 'Schließen',
    driverModalPrompt: 'Dem Fahrer zeigen (Kurzzeichen)',
    schematicMapNote: 'Offline-Routendiagramm (ohne externes Tracking)',
    stopsSuffix: 'Stopps',
  },
  ar: {
    dir: 'rtl',
    htmlLang: 'ar',
    zeroPiiBadge: 'بدون تسجيل دخول · صفر بيانات شخصية',
    loginFreeNote: 'تصفّح التقويم التفاعلي وخريطة المسار وصوّت بدون حساب. لا يتم تصدير أرقام الغرف أو الجوازات أو الحجوزات أو الهواتف أو البريد أو الحساسية مطلقاً.',
    allDaysLabel: 'كل الأيام',
    dayPrefix: 'اليوم',
    calendarHeading: 'التقويم التفاعلي للرحلة',
    mapTimelineHeading: 'الخط الزمني لخريطة المسار',
    cloneAppCta: 'نسخ المسار بنقرة واحدة في تطبيق Go2China',
    cloneWebFallbackCta: 'رابط بديل شامل',
    showDriverCardLabel: 'بطاقة السائق بالصينية',
    voteKeepLabel: 'إبقاء',
    voteSwapLabel: 'اقتراح بديل',
    officialOnlyLabel: 'القناة الرسمية فقط',
    closeLabel: 'إغلاق',
    driverModalPrompt: 'أظهر هذه الشاشة للسائق (صينية مبسطة)',
    schematicMapNote: 'مخطط مسار دون اتصال (بدون تتبع خارجي)',
    stopsSuffix: 'محطات',
  },
};

// ---------------------------------------------------------------------------
// 1. Unified Pure Frontend Zero-PII Validation (NFKC + Ignorables + Homoglyphs)
// ---------------------------------------------------------------------------

function luhnValid(digits: string): boolean {
  if (!/^\d{13,19}$/.test(digits)) return false;
  if (/^(\d)\1+$/.test(digits)) return false;
  let sum = 0;
  let dbl = false;
  for (let i = digits.length - 1; i >= 0; i -= 1) {
    let d = digits.charCodeAt(i) - 48;
    if (dbl) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    sum += d;
    dbl = !dbl;
  }
  return sum % 10 === 0;
}

export function normalizeForH5PiiScan(text: string): string {
  return text
    .normalize('NFKC')
    .replace(IGNORABLE_STRIP_RE, '')
    .replace(/[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]/g, '-');
}

function foldHomoglyphsForH5Scan(norm: string): string {
  let out = '';
  for (const ch of norm) {
    out += HOMOGLYPH_MAP[ch] ?? ch;
  }
  return out;
}

function toSnakeCase(raw: string): string {
  return raw
    .trim()
    .replace(/-/g, '_')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1_$2')
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .toLowerCase();
}

export function isForbiddenH5ShareKey(key: string): boolean {
  const norm = foldHomoglyphsForH5Scan(normalizeForH5PiiScan(String(key || ''))).trim();
  const lower = norm.toLowerCase();
  const snake = toSnakeCase(norm);
  if (FORBIDDEN_H5_ASCII_KEY_RE.test(lower) || FORBIDDEN_H5_ASCII_KEY_RE.test(snake)) {
    return true;
  }
  return FORBIDDEN_H5_CJK_KEY_TOKENS.some((tok) => norm.includes(tok));
}

function scanSingleH5Probe(probe: string): string | null {
  if (!probe) return null;
  if (EMAIL_RE.test(probe)) return 'email_detected';
  if (CN_ID_RE.test(probe)) return 'cn_id_detected';
  if (
    CN_MOBILE_RE.test(probe) ||
    INTL_PHONE_RE.test(probe) ||
    INTL_COMPACT_PHONE_RE.test(probe) ||
    US_PHONE_RE.test(probe)
  ) {
    return 'phone_detected';
  }
  if (ROOM_RE.test(probe)) return 'room_number_detected';
  if (PNR_DIGIT_OR_SEP_RE.test(probe) || PNR_ALPHA_CODE_RE.test(probe)) {
    return 'pnr_or_booking_ref_detected';
  }
  if (CVV_RE.test(probe)) return 'cvv_detected';
  if (GUEST_LABEL_RE.test(probe) || GUEST_ZH_OR_HONORIFIC_RE.test(probe)) {
    return 'guest_name_detected';
  }
  if (PASSPORT_LABELED_RE.test(probe) || PASSPORT_UNLABELED_RE.test(probe)) {
    return 'passport_detected';
  }
  if (IBAN_RE.test(probe)) return 'iban_detected';
  if (ALLERGY_MED_RE.test(probe)) return 'allergy_or_medical_detected';
  CARD_CANDIDATE_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = CARD_CANDIDATE_RE.exec(probe)) !== null) {
    const digits = match[0].replace(/\D/g, '');
    if (luhnValid(digits)) return 'card_number_detected';
  }
  return null;
}

export function detectTripShareH5Pii(text: string): string | null {
  if (typeof text !== 'string' || !text) return null;
  const norm = normalizeForH5PiiScan(text);
  if (!norm) return null;
  const folded = foldHomoglyphsForH5Scan(norm);
  const compactNorm = norm.replace(/\s+/g, '');
  const compactFolded = folded.replace(/\s+/g, '');

  const seen = new Set<string>();
  for (const probe of [norm, folded, compactNorm, compactFolded]) {
    if (seen.has(probe)) continue;
    seen.add(probe);
    const reason = scanSingleH5Probe(probe);
    if (reason) return reason;
  }
  return null;
}

export function assertTripShareH5ZeroPii(value: unknown, path = '$'): void {
  if (typeof value === 'string') {
    const reason = detectTripShareH5Pii(value);
    if (reason) {
      throw new Error(`trip_share_h5_pii_blocked:${path}:${reason}`);
    }
    return;
  }
  if (Array.isArray(value)) {
    for (let i = 0; i < value.length; i += 1) {
      assertTripShareH5ZeroPii(value[i], `${path}[${i}]`);
    }
    return;
  }
  if (value && typeof value === 'object') {
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (isForbiddenH5ShareKey(k)) {
        throw new Error(`trip_share_h5_forbidden_key:${path}:${k}`);
      }
      assertTripShareH5ZeroPii(v, `${path}.${k}`);
    }
  }
}

export function sanitizeVoteCount(raw: unknown): number {
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw < 0) {
    return 0;
  }
  const floored = Math.floor(raw);
  return Number.isSafeInteger(floored) ? Math.min(floored, 999_999) : 0;
}

export function sanitizeVotesMap(
  rawVotes: unknown,
): Record<string, { upvote: number; swap: number }> {
  const out: Record<string, { upvote: number; swap: number }> = {};
  if (!rawVotes || typeof rawVotes !== 'object' || Array.isArray(rawVotes)) {
    return out;
  }
  for (const [slotKey, bucket] of Object.entries(rawVotes as Record<string, unknown>)) {
    if (!/^d\d{1,2}_s\d{1,2}$/.test(slotKey)) continue;
    if (!bucket || typeof bucket !== 'object' || Array.isArray(bucket)) continue;
    const b = bucket as Record<string, unknown>;
    out[slotKey] = {
      upvote: sanitizeVoteCount(b.upvote),
      swap: sanitizeVoteCount(b.swap),
    };
  }
  return out;
}

export function normalizeAppLocale(raw: string | null | undefined): TripShareAppLocale {
  const clean = String(raw || 'en').trim().toLowerCase().replace(/_/g, '-');
  if (clean === 'zh' || clean === 'zh-hans' || clean === 'zh-cn' || clean === 'zh-sg') return 'zh';
  const short = clean.split('-')[0] as TripShareAppLocale;
  return (SUPPORTED_APP_LOCALES as readonly string[]).includes(short) ? short : 'en';
}

export function normalizeWebLocale(raw: string | null | undefined): TripShareWebLocale {
  const clean = String(raw || 'en').trim().toLowerCase().replace(/_/g, '-');
  if (clean === 'ar' || clean.startsWith('ar-')) return 'ar';
  return normalizeAppLocale(clean);
}

function cleanPublicField(raw: unknown, field: string, maxLen: number, required = false): string | null {
  if (raw === null || raw === undefined) {
    if (required) throw new Error(`trip_share_h5_missing:${field}`);
    return null;
  }
  if (typeof raw !== 'string') {
    throw new Error(`trip_share_h5_invalid_type:${field}`);
  }
  const cleaned = raw.replace(/\u0000/g, '').normalize('NFC');
  const pii = detectTripShareH5Pii(cleaned);
  if (pii) {
    throw new Error(`trip_share_h5_pii_blocked:${field}:${pii}`);
  }
  const compact = cleaned.replace(IGNORABLE_STRIP_RE, '').replace(/\s+/g, ' ').trim();
  if (!compact) {
    if (required) throw new Error(`trip_share_h5_blank:${field}`);
    return null;
  }
  return compact.length > maxLen ? compact.slice(0, maxLen).trimEnd() : compact;
}

function sanitizeOptionalCoord(rawLat: unknown, rawLng: unknown): { lat: number | null; lng: number | null } {
  if (typeof rawLat !== 'number' || typeof rawLng !== 'number') {
    return { lat: null, lng: null };
  }
  if (!Number.isFinite(rawLat) || !Number.isFinite(rawLng)) {
    return { lat: null, lng: null };
  }
  if (rawLat < 18 || rawLat > 54 || rawLng < 73 || rawLng > 136) {
    return { lat: null, lng: null };
  }
  return { lat: Number(rawLat.toFixed(5)), lng: Number(rawLng.toFixed(5)) };
}

export function sanitizeTripShareH5Trip(
  rawTrip: unknown,
  options: { strictRejectForbiddenKeys?: boolean } = {},
): TripShareH5Trip {
  if (!rawTrip || typeof rawTrip !== 'object' || Array.isArray(rawTrip)) {
    throw new Error('trip_share_h5_invalid_trip');
  }
  if (options.strictRejectForbiddenKeys) {
    const scanKeys = (node: unknown, path: string): void => {
      if (Array.isArray(node)) {
        node.forEach((item, idx) => scanKeys(item, `${path}[${idx}]`));
        return;
      }
      if (node && typeof node === 'object') {
        for (const [k, v] of Object.entries(node as Record<string, unknown>)) {
          if (isForbiddenH5ShareKey(k)) {
            throw new Error(`trip_share_h5_forbidden_key:${path}:${k}`);
          }
          scanKeys(v, `${path}.${k}`);
        }
      }
    };
    scanKeys(rawTrip, 'trip');
  }

  const obj = rawTrip as Record<string, unknown>;
  const title = cleanPublicField(obj.title, 'title', 120, true)!;
  const locale = normalizeAppLocale(typeof obj.locale === 'string' ? obj.locale : 'en');
  const cityKeys: string[] = [];
  if (Array.isArray(obj.city_keys)) {
    for (const item of obj.city_keys.slice(0, 20)) {
      if (typeof item === 'string' && H5_CITY_KEY_RE.test(item.trim()) && !cityKeys.includes(item.trim())) {
        cityKeys.push(item.trim());
      }
    }
  }
  if (!Array.isArray(obj.days) || obj.days.length === 0 || obj.days.length > 30) {
    throw new Error('trip_share_h5_invalid_days');
  }

  const seenDayIndices = new Set<number>();
  const days: TripShareH5Day[] = obj.days.map((rawDay, idx) => {
    if (!rawDay || typeof rawDay !== 'object' || Array.isArray(rawDay)) {
      throw new Error(`trip_share_h5_invalid_day:${idx + 1}`);
    }
    const d = rawDay as Record<string, unknown>;
    const dayIndex = typeof d.day_index === 'number' && Number.isInteger(d.day_index) ? d.day_index : idx + 1;
    if (dayIndex < 1 || dayIndex > 30) {
      throw new Error(`trip_share_h5_invalid_day_index:${dayIndex}`);
    }
    if (seenDayIndices.has(dayIndex)) {
      throw new Error(`trip_share_h5_duplicate_day_index:${dayIndex}`);
    }
    seenDayIndices.add(dayIndex);

    const cityLabel = cleanPublicField(d.city_label, `days[${dayIndex}].city_label`, 64);
    const theme = cleanPublicField(d.theme, `days[${dayIndex}].theme`, 120);
    const rawStops = Array.isArray(d.stops) ? d.stops : [];
    if (rawStops.length > 20) {
      throw new Error(`trip_share_h5_too_many_stops:${dayIndex}`);
    }

    const stops: TripShareH5Stop[] = rawStops.map((rawStop, sIdx) => {
      if (!rawStop || typeof rawStop !== 'object' || Array.isArray(rawStop)) {
        throw new Error(`trip_share_h5_invalid_stop:${dayIndex}:${sIdx + 1}`);
      }
      const s = rawStop as Record<string, unknown>;
      const nameEn = cleanPublicField(s.name_en ?? s.name, `days[${dayIndex}].stops[${sIdx + 1}].name_en`, 120, true)!;
      const nameZh = cleanPublicField(s.name_zh, `days[${dayIndex}].stops[${sIdx + 1}].name_zh`, 120);
      const placeId = cleanPublicField(s.place_id, `days[${dayIndex}].stops[${sIdx + 1}].place_id`, 64);
      const areaLabel = cleanPublicField(s.area_label, `days[${dayIndex}].stops[${sIdx + 1}].area_label`, 80);
      const category = cleanPublicField(s.category, `days[${dayIndex}].stops[${sIdx + 1}].category`, 40) || 'sight';
      const rawSlot = cleanPublicField(s.time_slot, `days[${dayIndex}].stops[${sIdx + 1}].time_slot`, 32);
      const timeSlot = rawSlot && H5_TIME_SLOT_RE.test(rawSlot) ? rawSlot : null;
      const publicAddressZh = cleanPublicField(s.public_address_zh, `days[${dayIndex}].stops[${sIdx + 1}].public_address_zh`, 160);
      const officialBookingRule = cleanPublicField(s.official_booking_rule, `days[${dayIndex}].stops[${sIdx + 1}].official_booking_rule`, 240);
      const notesPublic = cleanPublicField(s.notes_public, `days[${dayIndex}].stops[${sIdx + 1}].notes_public`, 280);
      const coords = sanitizeOptionalCoord(s.lat, s.lng);

      return {
        stop_index: sIdx + 1,
        place_id: placeId,
        name_en: nameEn,
        name_zh: nameZh,
        area_label: areaLabel,
        category,
        time_slot: timeSlot,
        public_address_zh: publicAddressZh,
        official_only: Boolean(s.official_only),
        official_booking_rule: officialBookingRule,
        notes_public: notesPublic,
        lat: coords.lat,
        lng: coords.lng,
      };
    });

    return {
      day_index: dayIndex,
      city_label: cityLabel,
      theme,
      stops,
    };
  });

  const cleanTrip: TripShareH5Trip = {
    schema: 'G2C-trip-share.1',
    title,
    locale,
    city_keys: cityKeys,
    days_count: days.length,
    days,
    privacy_policy: 'strict_allowlist_zero_pii',
  };
  assertTripShareH5ZeroPii(cleanTrip, 'trip');
  return cleanTrip;
}

// ---------------------------------------------------------------------------
// 2. Positive-Allowlist Pure-Chinese BrightFace Stop Driver Card (Single Ack)
// ---------------------------------------------------------------------------

export function buildStopBrightFaceDriverCard(
  stop: Pick<TripShareH5Stop, 'name_zh' | 'public_address_zh'>,
): BrightFaceStopDriverCard | null {
  const mainRaw = (stop.name_zh || '').trim();
  const addrRaw = (stop.public_address_zh || '').trim();
  if (!mainRaw && !addrRaw) return null;

  const mainZh = mainRaw.normalize('NFC').replace(/您好|谢谢/g, '').trim();
  const addressZh = addrRaw.normalize('NFC').replace(/您好|谢谢/g, '').trim();
  const target = mainZh || addressZh;
  if (!target || !HAN_RE.test(target) || !BRIGHTFACE_POSITIVE_ALLOWLIST_RE.test(target)) return null;
  if (addressZh && !BRIGHTFACE_POSITIVE_ALLOWLIST_RE.test(addressZh)) return null;

  const greetingZh = '师傅您好，请送我到：';
  const closingZh = '谢谢！';
  const parts = [greetingZh, target];
  if (addressZh && addressZh !== target) parts.push(`地址：${addressZh}`);
  parts.push(closingZh);
  const fullTextZh = parts.join('\n');

  if (!BRIGHTFACE_POSITIVE_ALLOWLIST_RE.test(fullTextZh)) return null;
  if (detectTripShareH5Pii(fullTextZh) !== null) return null;
  if ((fullTextZh.match(/您好/g) || []).length !== 1) return null;
  if ((fullTextZh.match(/谢谢/g) || []).length !== 1) return null;

  return {
    greetingZh,
    mainZh: target,
    addressZh,
    closingZh,
    fullTextZh,
  };
}

// ---------------------------------------------------------------------------
// 3. Interactive Calendar View Engine
// ---------------------------------------------------------------------------

export function classifyTimePeriod(timeSlot: string | null | undefined): TimePeriodBucket {
  if (!timeSlot) return 'flexible';
  const m = timeSlot.match(/(\d{1,2}):(\d{2})/);
  if (!m) {
    const lower = timeSlot.toLowerCase();
    if (lower.includes('morning') || lower.includes('am')) return 'morning';
    if (lower.includes('afternoon')) return 'afternoon';
    if (lower.includes('evening') || lower.includes('night') || lower.includes('pm')) return 'evening';
    return 'flexible';
  }
  const hour = Number(m[1]);
  if (!Number.isInteger(hour) || hour < 0 || hour > 23) return 'flexible';
  if (hour < 12) return 'morning';
  if (hour < 17) return 'afternoon';
  return 'evening';
}

export function addDaysToIsoDate(isoDate: string | null | undefined, offsetDays: number): {
  isoDate: string | null;
  weekdayIndex: number | null;
} {
  if (!isoDate || !H5_ISO_DATE_RE.test(isoDate.trim())) {
    return { isoDate: null, weekdayIndex: null };
  }
  const [, yStr, mStr, dStr] = isoDate.trim().match(H5_ISO_DATE_RE)!;
  const year = Number(yStr);
  const month = Number(mStr);
  const day = Number(dStr);
  const base = new Date(Date.UTC(year, month - 1, day));
  if (
    base.getUTCFullYear() !== year ||
    base.getUTCMonth() !== month - 1 ||
    base.getUTCDate() !== day
  ) {
    return { isoDate: null, weekdayIndex: null };
  }
  const target = new Date(Date.UTC(year, month - 1, day + offsetDays));
  const outYear = String(target.getUTCFullYear()).padStart(4, '0');
  const outMonth = String(target.getUTCMonth() + 1).padStart(2, '0');
  const outDay = String(target.getUTCDate()).padStart(2, '0');
  return {
    isoDate: `${outYear}-${outMonth}-${outDay}`,
    weekdayIndex: target.getUTCDay(),
  };
}

export function buildInteractiveCalendarDays(
  trip: TripShareH5Trip,
  startDateIso?: string | null,
): InteractiveCalendarDay[] {
  assertTripShareH5ZeroPii(trip, 'calendar.trip');
  return trip.days.map((day, idx) => {
    const dateMeta = addDaysToIsoDate(startDateIso, idx);
    const periodCounts: Record<TimePeriodBucket, number> = {
      morning: 0,
      afternoon: 0,
      evening: 0,
      flexible: 0,
    };
    let officialOnlyCount = 0;
    let taxiCardCount = 0;

    const annotatedStops = day.stops.map((stop) => {
      const period = classifyTimePeriod(stop.time_slot);
      periodCounts[period] += 1;
      if (stop.official_only) officialOnlyCount += 1;
      if (buildStopBrightFaceDriverCard(stop) !== null) taxiCardCount += 1;
      return {
        ...stop,
        period,
        slotKey: `d${day.day_index}_s${stop.stop_index}`,
      };
    });

    return {
      dayIndex: day.day_index,
      isoDate: dateMeta.isoDate,
      weekdayIndex: dateMeta.weekdayIndex,
      cityLabel: day.city_label,
      theme: day.theme,
      stopCount: annotatedStops.length,
      officialOnlyCount,
      taxiCardCount,
      periodCounts,
      stops: annotatedStops,
    };
  });
}

export function filterCalendarDays(
  days: readonly InteractiveCalendarDay[],
  selectedDay: number | 'all',
): InteractiveCalendarDay[] {
  if (selectedDay === 'all') return [...days];
  return days.filter((d) => d.dayIndex === selectedDay);
}

// ---------------------------------------------------------------------------
// 4. Interactive Offline SVG Map Timeline Engine
// ---------------------------------------------------------------------------

export function buildMapTimeline(
  trip: TripShareH5Trip,
  selectedDay: number | 'all' = 'all',
): MapTimelineViewModel {
  assertTripShareH5ZeroPii(trip, 'map_timeline.trip');
  const filteredDays =
    selectedDay === 'all' ? trip.days : trip.days.filter((d) => d.day_index === selectedDay);

  const flatStops: Array<{ day: TripShareH5Day; stop: TripShareH5Stop }> = [];
  for (const day of filteredDays) {
    for (const stop of day.stops) {
      flatStops.push({ day, stop });
    }
  }

  const allHaveCoords =
    flatStops.length > 0 &&
    flatStops.every(
      (entry) =>
        typeof entry.stop.lat === 'number' &&
        typeof entry.stop.lng === 'number' &&
        Number.isFinite(entry.stop.lat) &&
        Number.isFinite(entry.stop.lng),
    );

  const coordinateMode: MapTimelineViewModel['coordinateMode'] = allHaveCoords
    ? 'public_poi_projected'
    : 'schematic_order';

  let minLat = Infinity;
  let maxLat = -Infinity;
  let minLng = Infinity;
  let maxLng = -Infinity;
  if (allHaveCoords) {
    for (const { stop } of flatStops) {
      minLat = Math.min(minLat, stop.lat!);
      maxLat = Math.max(maxLat, stop.lat!);
      minLng = Math.min(minLng, stop.lng!);
      maxLng = Math.max(maxLng, stop.lng!);
    }
  }

  const nodes: MapTimelineNode[] = flatStops.map(({ day, stop }, idx) => {
    let x: number;
    let y: number;

    if (allHaveCoords) {
      const spanLng = maxLng - minLng;
      const spanLat = maxLat - minLat;
      const normX = spanLng > 1e-6 ? (stop.lng! - minLng) / spanLng : 0.5;
      const normY = spanLat > 1e-6 ? (maxLat - stop.lat!) / spanLat : 0.5;
      x = Number((12 + normX * 76).toFixed(2));
      y = Number((14 + normY * 72).toFixed(2));
    } else {
      const cols = Math.min(4, Math.max(1, flatStops.length));
      const row = Math.floor(idx / cols);
      const colInRow = idx % cols;
      const totalRows = Math.max(1, Math.ceil(flatStops.length / cols));
      const effectiveCol = row % 2 === 0 ? colInRow : cols - 1 - colInRow;
      x = cols === 1 ? 50 : Number((14 + (effectiveCol / (cols - 1)) * 72).toFixed(2));
      y = totalRows === 1 ? 50 : Number((18 + (row / (totalRows - 1)) * 64).toFixed(2));
    }

    const slotKey = `d${day.day_index}_s${stop.stop_index}`;
    return {
      id: `node_${slotKey}`,
      sequence: idx + 1,
      dayIndex: day.day_index,
      stopIndex: stop.stop_index,
      slotKey,
      nameEn: stop.name_en,
      nameZh: stop.name_zh,
      cityLabel: day.city_label,
      areaLabel: stop.area_label,
      timeSlot: stop.time_slot,
      period: classifyTimePeriod(stop.time_slot),
      officialOnly: stop.official_only,
      x,
      y,
      coordinateSource: coordinateMode,
      brightFaceDriverCard: buildStopBrightFaceDriverCard(stop),
    };
  });

  const legs: MapTimelineLeg[] = [];
  for (let i = 0; i < nodes.length - 1; i += 1) {
    const a = nodes[i];
    const b = nodes[i + 1];
    legs.push({
      id: `leg_${a.sequence}_${b.sequence}`,
      fromNodeId: a.id,
      toNodeId: b.id,
      fromX: a.x,
      fromY: a.y,
      toX: b.x,
      toY: b.y,
      sameDay: a.dayIndex === b.dayIndex,
      dayIndex: a.dayIndex,
    });
  }

  const polylinePoints = nodes.map((n) => `${n.x},${n.y}`).join(' ');

  return {
    selectedDay,
    coordinateMode,
    nodes,
    legs,
    polylinePoints,
  };
}

// ---------------------------------------------------------------------------
// 5. One-Click Clone Deep Link Builder (`go2china://trip/clone?...`) + Universal Link Parity
// ---------------------------------------------------------------------------

export function buildTripCloneDeepLink(input: {
  shortId: string;
  refToken?: string | null;
  locale?: string | null;
  dayIndex?: number | null;
}): TripCloneLinks {
  const shortId = String(input.shortId || '').trim().toLowerCase();
  if (!H5_SHORT_ID_RE.test(shortId)) {
    throw new Error('trip_share_h5_invalid_short_id');
  }
  const appParams = new URLSearchParams();
  appParams.set('id', shortId);

  const universalParams = new URLSearchParams();
  universalParams.set('action', 'clone');

  if (input.refToken !== undefined && input.refToken !== null && String(input.refToken).trim() !== '') {
    const candidateRef = String(input.refToken).trim().toLowerCase();
    if (!H5_REF_TOKEN_RE.test(candidateRef)) {
      throw new Error('trip_share_h5_invalid_ref_token');
    }
    appParams.set('ref', candidateRef);
    universalParams.set('ref', candidateRef);
  }

  if (input.locale) {
    const normalizedLang = normalizeAppLocale(input.locale);
    appParams.set('lang', normalizedLang);
    universalParams.set('lang', normalizedLang);
  }

  if (input.dayIndex !== undefined && input.dayIndex !== null) {
    if (!Number.isInteger(input.dayIndex) || input.dayIndex < 1 || input.dayIndex > 30) {
      throw new Error('trip_share_h5_invalid_day_index');
    }
    appParams.set('day', String(input.dayIndex));
    universalParams.set('day', String(input.dayIndex));
  }

  const appSchemeUrl = `go2china://trip/clone?${appParams.toString()}`;
  const universalLinkUrl = `https://go2china.space/t/${shortId}?${universalParams.toString()}`;

  assertTripShareH5ZeroPii(appSchemeUrl, 'clone.app_scheme_url');
  assertTripShareH5ZeroPii(universalLinkUrl, 'clone.universal_link_url');

  return {
    shortId,
    appSchemeUrl,
    universalLinkUrl,
  };
}
