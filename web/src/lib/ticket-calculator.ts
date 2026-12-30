// Pure Beijing-time ticket release calculator backed by attraction_booking_rules.v1.json.
// China Standard Time (Asia/Shanghai) is UTC+8 year-round with no DST.

export interface AttractionRule {
  id: string;
  name: { en: string; zh: string };
  city: { en: string; zh: string };
  aliases: string[];
  requirement: string;
  window_days: number | null;
  release_time: string | null;
  passport: string;
  closed_weekdays: string[] | null;
  open_on_public_holidays: boolean;
  limits: { en: string[]; zh: string[] };
  notes: { en: string[]; zh: string[] };
  official_channel: { name: { en: string; zh: string }; url: string };
  official_only?: boolean;
  partner_links: boolean;
  commercial_policy?: string;
  sources: string[];
  checked_on: string;
}

const FORMAT_LOCALE_MAP: Record<string, string> = {
  en: 'en-US',
  zh: 'zh-CN',
  ja: 'ja-JP',
  ko: 'ko-KR',
  fr: 'fr-FR',
  es: 'es-ES',
  ru: 'ru-RU',
  de: 'de-DE',
  ar: 'ar',
};

export function resolveFormatLocale(toolLocale: string): string {
  return FORMAT_LOCALE_MAP[toolLocale] || 'en-US';
}

export function isOfficialOnlyRule(
  rule: Pick<AttractionRule, 'official_only' | 'partner_links' | 'commercial_policy'>,
): boolean {
  return Boolean(
    rule.official_only === true ||
      rule.partner_links === false ||
      rule.commercial_policy === 'official_only_zero_commission',
  );
}

export function filterAttractionRules(
  rules: readonly AttractionRule[],
  filter: { cityEn?: string; query?: string },
): AttractionRule[] {
  const cityTarget = (filter.cityEn || '').trim().toLowerCase();
  const q = (filter.query || '').trim().toLowerCase();
  return rules.filter((r) => {
    if (cityTarget && r.city.en.toLowerCase() !== cityTarget) return false;
    if (!q) return true;
    const hay = [
      r.name.en,
      r.name.zh,
      r.city.en,
      r.city.zh,
      ...(r.aliases || []),
    ]
      .join(' ')
      .toLowerCase();
    return hay.includes(q);
  });
}

export type ReleaseStatus = 'invalid_date' | 'upcoming' | 'open' | 'date_only' | 'no_fixed_window';

export interface TicketReleaseResult {
  status: ReleaseStatus;
  attractionId: string;
  visitDate: string;
  weekday: string;
  isNormallyClosed: boolean;
  openOnPublicHolidays: boolean;
  releaseDateBeijing: string | null;
  releaseTimeBeijing: string | null;
  releaseUtcMs: number | null;
  countdown: { days: number; hours: number; minutes: number } | null;
  passport: string;
  requirement: string;
  windowDays: number | null;
  checkedOn: string;
  officialChannel: { name: { en: string; zh: string }; url: string };
}

const WEEKDAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'] as const;
const BEIJING_OFFSET_MS = 8 * 60 * 60 * 1000;

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

export function parseIsoDate(dateStr: string): { year: number; month: number; day: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((dateStr || '').trim());
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  const check = new Date(Date.UTC(year, month - 1, day));
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    return null;
  }
  return { year, month, day };
}

export function shiftIsoDate(dateStr: string, deltaDays: number): string | null {
  const parsed = parseIsoDate(dateStr);
  if (!parsed) return null;
  const ms = Date.UTC(parsed.year, parsed.month - 1, parsed.day + deltaDays);
  const d = new Date(ms);
  return `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())}`;
}

export function weekdayOfIsoDate(dateStr: string): string | null {
  const parsed = parseIsoDate(dateStr);
  if (!parsed) return null;
  const d = new Date(Date.UTC(parsed.year, parsed.month - 1, parsed.day));
  return WEEKDAYS[d.getUTCDay()];
}

export function beijingDateTimeToUtcMs(dateStr: string, timeStr: string): number | null {
  const parsed = parseIsoDate(dateStr);
  const tm = /^(\d{2}):(\d{2})$/.exec((timeStr || '').trim());
  if (!parsed || !tm) return null;
  const hour = Number(tm[1]);
  const minute = Number(tm[2]);
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return null;
  return Date.UTC(parsed.year, parsed.month - 1, parsed.day, hour, minute, 0) - BEIJING_OFFSET_MS;
}

export function todayInBeijing(nowUtcMs = Date.now()): string {
  const d = new Date(nowUtcMs + BEIJING_OFFSET_MS);
  return `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())}`;
}

export function formatLocalTime(
  utcMs: number,
  locale = 'en-US',
  timeZone?: string,
): { formatted: string; timeZone: string } {
  const resolvedTz = timeZone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const fmt = new Intl.DateTimeFormat(locale, {
    timeZone: resolvedTz,
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZoneName: 'short',
  });
  return { formatted: fmt.format(new Date(utcMs)), timeZone: resolvedTz };
}

export function calculateTicketRelease(
  rule: AttractionRule,
  visitDate: string,
  nowUtcMs = Date.now(),
): TicketReleaseResult {
  const weekday = weekdayOfIsoDate(visitDate);
  if (!weekday) {
    return {
      status: 'invalid_date',
      attractionId: rule.id,
      visitDate,
      weekday: '',
      isNormallyClosed: false,
      openOnPublicHolidays: rule.open_on_public_holidays,
      releaseDateBeijing: null,
      releaseTimeBeijing: null,
      releaseUtcMs: null,
      countdown: null,
      passport: rule.passport,
      requirement: rule.requirement,
      windowDays: rule.window_days,
      checkedOn: rule.checked_on,
      officialChannel: rule.official_channel,
    };
  }

  const closedList = Array.isArray(rule.closed_weekdays) ? rule.closed_weekdays : [];
  const isNormallyClosed = closedList.includes(weekday);

  if (rule.window_days === null) {
    return {
      status: 'no_fixed_window',
      attractionId: rule.id,
      visitDate,
      weekday,
      isNormallyClosed,
      openOnPublicHolidays: rule.open_on_public_holidays,
      releaseDateBeijing: null,
      releaseTimeBeijing: null,
      releaseUtcMs: null,
      countdown: null,
      passport: rule.passport,
      requirement: rule.requirement,
      windowDays: null,
      checkedOn: rule.checked_on,
      officialChannel: rule.official_channel,
    };
  }

  const releaseDateBeijing = shiftIsoDate(visitDate, -rule.window_days);
  if (!releaseDateBeijing || !rule.release_time) {
    return {
      status: 'date_only',
      attractionId: rule.id,
      visitDate,
      weekday,
      isNormallyClosed,
      openOnPublicHolidays: rule.open_on_public_holidays,
      releaseDateBeijing,
      releaseTimeBeijing: null,
      releaseUtcMs: null,
      countdown: null,
      passport: rule.passport,
      requirement: rule.requirement,
      windowDays: rule.window_days,
      checkedOn: rule.checked_on,
      officialChannel: rule.official_channel,
    };
  }

  const releaseUtcMs = beijingDateTimeToUtcMs(releaseDateBeijing, rule.release_time);
  if (releaseUtcMs === null) {
    return {
      status: 'date_only',
      attractionId: rule.id,
      visitDate,
      weekday,
      isNormallyClosed,
      openOnPublicHolidays: rule.open_on_public_holidays,
      releaseDateBeijing,
      releaseTimeBeijing: rule.release_time,
      releaseUtcMs: null,
      countdown: null,
      passport: rule.passport,
      requirement: rule.requirement,
      windowDays: rule.window_days,
      checkedOn: rule.checked_on,
      officialChannel: rule.official_channel,
    };
  }

  const diffMs = releaseUtcMs - nowUtcMs;
  if (diffMs <= 0) {
    return {
      status: 'open',
      attractionId: rule.id,
      visitDate,
      weekday,
      isNormallyClosed,
      openOnPublicHolidays: rule.open_on_public_holidays,
      releaseDateBeijing,
      releaseTimeBeijing: rule.release_time,
      releaseUtcMs,
      countdown: { days: 0, hours: 0, minutes: 0 },
      passport: rule.passport,
      requirement: rule.requirement,
      windowDays: rule.window_days,
      checkedOn: rule.checked_on,
      officialChannel: rule.official_channel,
    };
  }

  const totalMinutes = Math.ceil(diffMs / 60000);
  const days = Math.floor(totalMinutes / (60 * 24));
  const hours = Math.floor((totalMinutes % (60 * 24)) / 60);
  const minutes = totalMinutes % 60;

  return {
    status: 'upcoming',
    attractionId: rule.id,
    visitDate,
    weekday,
    isNormallyClosed,
    openOnPublicHolidays: rule.open_on_public_holidays,
    releaseDateBeijing,
    releaseTimeBeijing: rule.release_time,
    releaseUtcMs,
    countdown: { days, hours, minutes },
    passport: rule.passport,
    requirement: rule.requirement,
    windowDays: rule.window_days,
    checkedOn: rule.checked_on,
    officialChannel: rule.official_channel,
  };
}
