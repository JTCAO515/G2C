import { GUIDES_EN } from './guides-en';
import { GUIDES_JA } from './guides-ja';
import { GUIDES_KO } from './guides-ko';
import { GUIDES_FR } from './guides-fr';
import { GUIDES_ES } from './guides-es';
import { GUIDES_RU } from './guides-ru';
import { GUIDES_DE } from './guides-de';
import { GUIDES_AR } from './guides-ar';
import { GUIDE_LAST_VERIFIED } from './guides-fact-meta';
import type { GuideEntry, GuideLocale, GuideSlug } from './guides-types';

const BY_LOCALE: Record<GuideLocale, GuideEntry[]> = {
  en: GUIDES_EN,
  ja: GUIDES_JA,
  ko: GUIDES_KO,
  fr: GUIDES_FR,
  es: GUIDES_ES,
  ru: GUIDES_RU,
  de: GUIDES_DE,
  ar: GUIDES_AR,
};

export function getGuides(locale: GuideLocale): GuideEntry[] {
  return BY_LOCALE[locale];
}

export function getGuide(locale: GuideLocale, slug: string): GuideEntry {
  const found = BY_LOCALE[locale].find((g) => g.slug === slug);
  if (!found) {
    throw new Error(`Unknown guide ${locale}/${slug}`);
  }
  return found;
}

export function getGuideVerifiedDate(slug: GuideSlug): string {
  return GUIDE_LAST_VERIFIED[slug];
}
