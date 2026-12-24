export type SiteNoticeSeverity = 'info' | 'warning';

export interface SiteNotice {
  id: string;
  title_en: string;
  title_zh: string;
  body_en: string;
  body_zh: string;
  starts_at?: string | null;
  ends_at?: string | null;
  severity?: SiteNoticeSeverity;
}

/**
 * Single static configuration slot for the site-wide operational notice banner
 * (Refs #3021). Leave as `null` when no announcement is active so the live site
 * renders zero banner markup and zero visual change.
 *
 * Example:
 * export const SITE_NOTICE: SiteNotice | null = {
 *   id: 'beta-account-cleanup-2027-01',
 *   title_en: 'Notice title',
 *   title_zh: '公告标题',
 *   body_en: 'Notice body in English.',
 *   body_zh: '中文公告正文。',
 *   starts_at: '2027-01-20T00:00:00Z',
 *   ends_at: '2027-02-01T00:00:00Z',
 *   severity: 'warning',
 * };
 */
export const SITE_NOTICE: SiteNotice | null = null;

const ALLOWED_SEVERITIES = new Set<string>(['info', 'warning']);
const ISO_WITH_TZ = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/i;

function parseIsoWithTimezone(value: string | null | undefined): number | null | 'invalid' {
  if (value === undefined || value === null) return null;
  if (typeof value !== 'string') return 'invalid';
  const trimmed = value.trim();
  if (!trimmed || !ISO_WITH_TZ.test(trimmed)) return 'invalid';
  const parsed = Date.parse(trimmed);
  return Number.isFinite(parsed) ? parsed : 'invalid';
}

function hasText(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

export function isSiteNoticeActive(
  notice: SiteNotice | null | undefined,
  now: Date = new Date(),
): notice is SiteNotice {
  if (!notice || typeof notice !== 'object') return false;
  if (
    !hasText(notice.id) ||
    !hasText(notice.title_en) ||
    !hasText(notice.title_zh) ||
    !hasText(notice.body_en) ||
    !hasText(notice.body_zh)
  ) {
    return false;
  }
  const severity = notice.severity ?? 'info';
  if (!ALLOWED_SEVERITIES.has(severity)) return false;

  const startsAt = parseIsoWithTimezone(notice.starts_at);
  const endsAt = parseIsoWithTimezone(notice.ends_at);
  if (startsAt === 'invalid' || endsAt === 'invalid') return false;
  if (startsAt !== null && endsAt !== null && startsAt > endsAt) return false;

  const currentMs = now.getTime();
  if (!Number.isFinite(currentMs)) return false;
  if (startsAt !== null && currentMs < startsAt) return false;
  if (endsAt !== null && currentMs >= endsAt) return false;
  return true;
}

export function getActiveSiteNotice(
  now: Date = new Date(),
  source: SiteNotice | null | undefined = SITE_NOTICE,
): SiteNotice | null {
  return isSiteNoticeActive(source, now) ? source : null;
}

export function resolveSiteNoticeCopy(
  notice: SiteNotice,
  locale: string,
): { title: string; body: string; lang: 'en' | 'zh-CN' } {
  if (locale === 'zh' || locale.toLowerCase().startsWith('zh-')) {
    return {
      title: notice.title_zh.trim(),
      body: notice.body_zh.trim(),
      lang: 'zh-CN',
    };
  }
  return {
    title: notice.title_en.trim(),
    body: notice.body_en.trim(),
    lang: 'en',
  };
}
