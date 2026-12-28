// Header & Footer chrome copy for all 9 site & tool locales (8 core languages + Arabic RTL).
import { COPY } from './locales';
import type { ToolLocale } from './guides-types';
import type { PageLocaleCode } from './seo';
import type { LocaleCopy } from './types';

export interface ChromeCopy {
  code: PageLocaleCode;
  nav: LocaleCopy['nav'];
  footer: LocaleCopy['footer'];
}

export function getToolChromeCopy(locale: ToolLocale): ChromeCopy {
  return COPY[locale];
}
