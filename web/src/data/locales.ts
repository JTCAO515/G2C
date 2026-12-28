import { EN_ZH } from './locales-en-zh';
import { JA_KO } from './locales-ja-ko';
import { FR_ES } from './locales-fr-es';
import { RU_AR } from './locales-ru-ar';
import { DE_LOCALE } from './locales-de';
import type { LocaleCode } from './seo';
import type { LocaleCopy } from './types';

export const COPY: Record<LocaleCode, LocaleCopy> = {
  ...EN_ZH,
  ...JA_KO,
  ...FR_ES,
  ...RU_AR,
  ...DE_LOCALE,
};
