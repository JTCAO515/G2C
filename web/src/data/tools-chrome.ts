// Header & Footer chrome copy for all 9 tool locales (reuses COPY for the 8 homepage locales
// and adds complete German chrome for /de/tools/* so German pages have zero English chrome leaks).
import { COPY } from './locales';
import type { ToolLocale } from './guides-types';
import type { PageLocaleCode } from './seo';
import type { LocaleCopy } from './types';

export interface ChromeCopy {
  code: PageLocaleCode;
  nav: LocaleCopy['nav'];
  footer: LocaleCopy['footer'];
}

const DE_CHROME: ChromeCopy = {
  code: 'de',
  nav: {
    guides: 'Reiseführer',
    tools: 'Kostenlose Tools',
    tour: 'Produkt',
    toolkit: 'Toolkit',
    trust: 'Sicherheit',
    methodology: 'Methodik',
    faq: 'FAQ',
    signIn: 'Anmelden',
    resumeChat: 'Chat fortsetzen',
    menu: 'Menü',
  },
  footer: {
    tagline: 'Reise durch China wie mit einem Freund vor Ort.',
    companyName: 'Guangzhou Chuangjing Technology Co., Ltd.',
    companyAddress:
      'Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China',
    credits: 'Bildnachweise',
    privacy: 'Datenschutz',
    methodology: 'Prüfmethodik',
    langsLabel: 'Sprachen',
  },
};

export function getToolChromeCopy(locale: ToolLocale): ChromeCopy {
  if (locale === 'de') return DE_CHROME;
  return COPY[locale];
}
