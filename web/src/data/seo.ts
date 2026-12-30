import { resolveAppStoreUrl } from '../lib/aasa.ts';

export const SITE_URL = 'https://go2china.space';
export const BRAND_NAME = 'Go2China';
export const ASSISTANT_NAME = 'Lio';
export const LEGAL_ENTITY_NAME = 'Guangzhou Chuangjing Technology Co., Ltd.';
export const LEGAL_ENTITY_ADDRESS =
  'Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China';
export const PARENT_ORG_ID = 'https://contextjump.tech/#organization';
export const PARENT_ORG_NAME = 'ContextJump Tech';
export const PARENT_ORG_URL = 'https://contextjump.tech/';
export const ECOSYSTEM_SAME_AS = [
  'https://contextjump.tech/',
  'https://ipjump.space/',
  'https://tokenjump.space/',
  'https://cjtech.space/',
];
export const ICP_FILING_URL = 'https://beian.miit.gov.cn/';
export const WEB_ICP_FILING_NUMBER = '粤ICP备2026210160号';
export const APP_ICP_FILING_NUMBER = '粤ICP备2026210160号-2A';
export const ICP_FILING_NUMBER = APP_ICP_FILING_NUMBER;
export const SUPPORT_EMAIL = 'admin@go2china.space';
export const PARTNERSHIP_EMAIL = 'hello@go2china.space';

export const LOCALE_CODES = ['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de', 'ar'] as const;
export type LocaleCode = (typeof LOCALE_CODES)[number];

export const TOOL_LOCALES = ['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de', 'ar'] as const;
export type ToolLocaleCode = (typeof TOOL_LOCALES)[number];
export type PageLocaleCode = LocaleCode | ToolLocaleCode;

export interface LocaleMeta {
  code: PageLocaleCode;
  htmlLang: string;
  hreflang: string;
  ogLocale: string;
  nativeLabel: string;
  path: string;
  dir: 'ltr' | 'rtl';
}

export const LOCALES: Record<LocaleCode, LocaleMeta> = {
  en: {
    code: 'en',
    htmlLang: 'en',
    hreflang: 'en',
    ogLocale: 'en_US',
    nativeLabel: 'English',
    path: '/',
    dir: 'ltr',
  },
  zh: {
    code: 'zh',
    htmlLang: 'zh-CN',
    hreflang: 'zh-Hans',
    ogLocale: 'zh_CN',
    nativeLabel: '简体中文',
    path: '/zh',
    dir: 'ltr',
  },
  ja: {
    code: 'ja',
    htmlLang: 'ja',
    hreflang: 'ja',
    ogLocale: 'ja_JP',
    nativeLabel: '日本語',
    path: '/ja',
    dir: 'ltr',
  },
  ko: {
    code: 'ko',
    htmlLang: 'ko',
    hreflang: 'ko',
    ogLocale: 'ko_KR',
    nativeLabel: '한국어',
    path: '/ko',
    dir: 'ltr',
  },
  fr: {
    code: 'fr',
    htmlLang: 'fr',
    hreflang: 'fr',
    ogLocale: 'fr_FR',
    nativeLabel: 'Français',
    path: '/fr',
    dir: 'ltr',
  },
  es: {
    code: 'es',
    htmlLang: 'es',
    hreflang: 'es',
    ogLocale: 'es_ES',
    nativeLabel: 'Español',
    path: '/es',
    dir: 'ltr',
  },
  ru: {
    code: 'ru',
    htmlLang: 'ru',
    hreflang: 'ru',
    ogLocale: 'ru_RU',
    nativeLabel: 'Русский',
    path: '/ru',
    dir: 'ltr',
  },
  de: {
    code: 'de',
    htmlLang: 'de',
    hreflang: 'de',
    ogLocale: 'de_DE',
    nativeLabel: 'Deutsch',
    path: '/de',
    dir: 'ltr',
  },
  ar: {
    code: 'ar',
    htmlLang: 'ar',
    hreflang: 'ar',
    ogLocale: 'ar',
    nativeLabel: 'العربية',
    path: '/ar',
    dir: 'rtl',
  },
};

// Keep homepage select option order aligned with the web/i18n.js selector (8 core languages + Arabic RTL).
export const SELECT_LOCALE_ORDER: LocaleCode[] = ['en', 'zh', 'ru', 'es', 'ar', 'fr', 'de', 'ja', 'ko'];

// 9-language tool hub selector order (all 8 core languages + Arabic RTL).
export const TOOL_SELECT_LOCALE_ORDER: ToolLocaleCode[] = [
  'en',
  'zh',
  'ru',
  'es',
  'ar',
  'fr',
  'de',
  'ja',
  'ko',
];

export const PAGE_LOCALES: Record<PageLocaleCode, LocaleMeta> = {
  ...LOCALES,
};

// Consistent entity disambiguation sentence used across HTML, JSON-LD and llms.txt.
export const ENTITY_DEFINITION_EN =
  'Go2China (go2china.space) is a travel companion app and web service for international visitors to mainland China, featuring Lio, an AI travel adviser that helps travellers decide before they go, follow day-by-day plans, handle taxis, menus and translation on the street, and control what is remembered.';

export function canonicalUrl(pathname: string): string {
  if (pathname === '/' || pathname === '') return `${SITE_URL}/`;
  const clean = pathname.replace(/\?.*$/, '').replace(/#.*$/, '').replace(/\/+$/, '');
  return `${SITE_URL}${clean.startsWith('/') ? clean : `/${clean}`}`;
}

export function alternateLinksForHome() {
  return [
    ...LOCALE_CODES.map((code) => ({
      hreflang: LOCALES[code].hreflang,
      href: canonicalUrl(LOCALES[code].path),
    })),
    { hreflang: 'x-default', href: canonicalUrl('/') },
  ];
}

export const GUIDE_LOCALES = ['en', 'ja', 'ko', 'fr', 'es', 'ru', 'de', 'ar'] as const;
export type GuideLocaleCode = (typeof GUIDE_LOCALES)[number];

export function localizedSubpath(locale: PageLocaleCode, subpath: string): string {
  const clean = subpath.startsWith('/') ? subpath : `/${subpath}`;
  return locale === 'en' ? clean : `/${locale}${clean}`;
}

export function toolLangRoutesFor(subpath: string): Record<ToolLocaleCode, string> {
  return Object.fromEntries(
    TOOL_LOCALES.map((code) => [code, localizedSubpath(code, subpath)]),
  ) as Record<ToolLocaleCode, string>;
}

export function alternateLinksForSubpath(
  subpath: string,
  locales: readonly PageLocaleCode[] = GUIDE_LOCALES,
) {
  return [
    ...locales.map((code) => ({
      hreflang: PAGE_LOCALES[code].hreflang,
      href: canonicalUrl(localizedSubpath(code, subpath)),
    })),
    { hreflang: 'x-default', href: canonicalUrl(localizedSubpath('en', subpath)) },
  ];
}

export function buildHomeJsonLd(params: {
  locale: LocaleCode;
  title: string;
  description: string;
  faqs: Array<{ q: string; a: string }>;
}) {
  const meta = LOCALES[params.locale];
  const pageUrl = canonicalUrl(meta.path);
  const runtimeEnv = (
    globalThis as { process?: { env?: Record<string, string | undefined> } }
  ).process?.env;
  const importMetaEnv =
    typeof import.meta !== 'undefined'
      ? (import.meta as { env?: Record<string, string | undefined> }).env
      : undefined;
  const appStoreUrl = resolveAppStoreUrl({
    PUBLIC_APP_STORE_ID:
      importMetaEnv?.PUBLIC_APP_STORE_ID || runtimeEnv?.PUBLIC_APP_STORE_ID,
    APPLE_APP_STORE_ID:
      importMetaEnv?.APPLE_APP_STORE_ID || runtimeEnv?.APPLE_APP_STORE_ID,
  });
  return {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Organization',
        '@id': `${SITE_URL}/#organization`,
        name: 'Go2China',
        legalName: 'Guangzhou Chuangjing Technology Co., Ltd.',
        url: `${SITE_URL}/`,
        logo: {
          '@type': 'ImageObject',
          url: `${SITE_URL}/assets/g2c-logo.png`,
          width: 192,
          height: 192,
        },
        email: SUPPORT_EMAIL,
        parentOrganization: {
          '@type': 'Organization',
          '@id': PARENT_ORG_ID,
          name: PARENT_ORG_NAME,
          legalName: LEGAL_ENTITY_NAME,
          url: PARENT_ORG_URL,
        },
        sameAs: ECOSYSTEM_SAME_AS,
        address: {
          '@type': 'PostalAddress',
          streetAddress: 'Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District',
          addressLocality: 'Guangzhou',
          addressRegion: 'Guangdong',
          addressCountry: 'CN',
        },
        description: ENTITY_DEFINITION_EN,
        contactPoint: [
          {
            '@type': 'ContactPoint',
            email: SUPPORT_EMAIL,
            contactType: 'customer support',
            availableLanguage: LOCALE_CODES.map((c) => LOCALES[c].htmlLang),
          },
          {
            '@type': 'ContactPoint',
            email: PARTNERSHIP_EMAIL,
            contactType: 'sales',
            availableLanguage: ['en', 'zh-CN'],
          },
        ],
      },
      {
        '@type': 'WebSite',
        '@id': `${SITE_URL}/#website`,
        url: `${SITE_URL}/`,
        name: 'Go2China',
        alternateName: 'go2china.space',
        description: ENTITY_DEFINITION_EN,
        inLanguage: LOCALE_CODES.map((c) => LOCALES[c].htmlLang),
        publisher: { '@id': `${SITE_URL}/#organization` },
      },
      {
        '@type': ['SoftwareApplication', 'MobileApplication'],
        '@id': `${SITE_URL}/#app`,
        name: 'Go2China',
        alternateName: 'Go2China app with Lio',
        applicationCategory: 'TravelApplication',
        operatingSystem: 'iOS, Web',
        url: `${SITE_URL}/`,
        image: `${SITE_URL}/assets/og.jpg`,
        description: ENTITY_DEFINITION_EN,
        // The iOS App ships all 8 core languages (en, zh-Hans, ja, ko, fr, es, ru, de);
        // the website additionally includes Arabic (ar) as a 9th localized landing & tools route.
        inLanguage: ['en', 'zh-Hans', 'ja', 'ko', 'fr', 'es', 'ru', 'de'],
        creator: {
          '@type': 'Organization',
          '@id': PARENT_ORG_ID,
          name: PARENT_ORG_NAME,
          url: PARENT_ORG_URL,
        },
        publisher: { '@id': `${SITE_URL}/#organization` },
        featureList: [
          'Focus-first Lio chat with AnswerBlock v2 decision cards (one recommendation, two reasons, one trade-off)',
          'Trip planner with Now and Full Plan views plus offline-ready pure Chinese Show Cards',
          'Offline mainland China emergency hotlines (110/120/119/122/12308/12367) and anti-scam cards',
          '9-language free web travel tools: 240h visa checker, ticket drop calculator, Weixin Pay fee calculator, train vs flight, Chinese taxi cards, 11% tax refund calculator, eSIM lock checker and allergy/Halal cards',
          'Bilingual remote concierge request service for mainland phone calls and non-exclusive restaurant bookings',
          'User-controlled travel memory with strict zero-PII boundaries',
          'Transparent hand-offs to official channels (12306, DiDi, Amap, Trip.com)',
        ],
        ...(appStoreUrl ? { downloadUrl: appStoreUrl } : {}),
        offers: {
          '@type': 'Offer',
          price: '0',
          priceCurrency: 'USD',
          availability: 'https://schema.org/InStock',
          url: appStoreUrl || `${SITE_URL}/`,
        },
      },
      {
        '@type': 'WebPage',
        '@id': `${pageUrl}#webpage`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        inLanguage: meta.htmlLang,
        isPartOf: { '@id': `${SITE_URL}/#website` },
        about: { '@id': `${SITE_URL}/#app` },
        publisher: { '@id': `${SITE_URL}/#organization` },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          {
            '@type': 'ListItem',
            position: 1,
            name: 'Go2China',
            item: pageUrl,
          },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: meta.htmlLang,
        isPartOf: { '@id': `${pageUrl}#webpage` },
        mainEntity: params.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: {
            '@type': 'Answer',
            text: item.a,
          },
        })),
      },
    ],
  };
}

export function buildMethodologyJsonLd(params: { title: string; description: string; dateModified: string }) {
  const pageUrl = canonicalUrl('/methodology');
  return {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Organization',
        '@id': `${SITE_URL}/#organization`,
        name: 'Go2China',
        url: `${SITE_URL}/`,
        logo: {
          '@type': 'ImageObject',
          url: `${SITE_URL}/assets/g2c-logo.png`,
          width: 192,
          height: 192,
        },
      },
      {
        '@type': 'WebSite',
        '@id': `${SITE_URL}/#website`,
        url: `${SITE_URL}/`,
        name: 'Go2China',
        publisher: { '@id': `${SITE_URL}/#organization` },
      },
      {
        '@type': 'TechArticle',
        '@id': `${pageUrl}#article`,
        url: pageUrl,
        headline: params.title,
        description: params.description,
        inLanguage: 'en',
        dateModified: params.dateModified,
        author: { '@id': `${SITE_URL}/#organization` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        isPartOf: { '@id': `${SITE_URL}/#website` },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Verification methodology', item: pageUrl },
        ],
      },
    ],
  };
}

export function buildCompliancePageJsonLd(params: {
  path: '/terms' | '/refund-policy' | '/support';
  pageType: 'WebPage' | 'ContactPage';
  name: string;
  title: string;
  description: string;
  dateModified: string;
}) {
  const pageUrl = canonicalUrl(params.path);
  return {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Organization',
        '@id': `${SITE_URL}/#organization`,
        name: 'Go2China',
        legalName: LEGAL_ENTITY_NAME,
        url: `${SITE_URL}/`,
        logo: {
          '@type': 'ImageObject',
          url: `${SITE_URL}/assets/g2c-logo.png`,
          width: 192,
          height: 192,
        },
        email: SUPPORT_EMAIL,
        address: {
          '@type': 'PostalAddress',
          streetAddress: 'Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District',
          addressLocality: 'Guangzhou',
          addressRegion: 'Guangdong',
          addressCountry: 'CN',
        },
        contactPoint: [
          {
            '@type': 'ContactPoint',
            email: SUPPORT_EMAIL,
            contactType: 'customer support',
            availableLanguage: ['en', 'zh-CN'],
          },
          {
            '@type': 'ContactPoint',
            email: PARTNERSHIP_EMAIL,
            contactType: 'sales',
            availableLanguage: ['en', 'zh-CN'],
          },
        ],
      },
      {
        '@type': 'WebSite',
        '@id': `${SITE_URL}/#website`,
        url: `${SITE_URL}/`,
        name: 'Go2China',
        publisher: { '@id': `${SITE_URL}/#organization` },
      },
      {
        '@type': params.pageType,
        '@id': `${pageUrl}#webpage`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        inLanguage: 'en',
        dateModified: params.dateModified,
        isPartOf: { '@id': `${SITE_URL}/#website` },
        publisher: { '@id': `${SITE_URL}/#organization` },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: params.name, item: pageUrl },
        ],
      },
    ],
  };
}

function sharedGraphNodes() {
  return [
    {
      '@type': 'Organization',
      '@id': `${SITE_URL}/#organization`,
      name: 'Go2China',
      url: `${SITE_URL}/`,
      parentOrganization: {
        '@type': 'Organization',
        '@id': PARENT_ORG_ID,
        name: PARENT_ORG_NAME,
        url: PARENT_ORG_URL,
      },
      logo: {
        '@type': 'ImageObject',
        url: `${SITE_URL}/assets/g2c-logo.png`,
        width: 192,
        height: 192,
      },
    },
    {
      '@type': 'WebSite',
      '@id': `${SITE_URL}/#website`,
      url: `${SITE_URL}/`,
      name: 'Go2China',
      publisher: { '@id': `${SITE_URL}/#organization` },
    },
  ];
}

export function buildGuideJsonLd(params: {
  locale: GuideLocaleCode;
  slug: string;
  title: string;
  description: string;
  dateModified: string;
  guidesLabel: string;
  faqs: Array<{ q: string; a: string }>;
  sources: Array<{ label: string; url: string }>;
}) {
  const meta = PAGE_LOCALES[params.locale];
  const homeUrl = canonicalUrl(meta.path);
  const indexUrl = canonicalUrl(localizedSubpath(params.locale, '/guides'));
  const pageUrl = canonicalUrl(localizedSubpath(params.locale, `/guides/${params.slug}`));
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'Article',
        '@id': `${pageUrl}#article`,
        url: pageUrl,
        headline: params.title,
        description: params.description,
        inLanguage: meta.htmlLang,
        datePublished: '2026-12-23',
        dateModified: params.dateModified,
        author: { '@id': `${SITE_URL}/#organization` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        isPartOf: { '@id': `${SITE_URL}/#website` },
        citation: params.sources.map((s) => s.url),
        mainEntityOfPage: pageUrl,
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: homeUrl },
          { '@type': 'ListItem', position: 2, name: params.guidesLabel, item: indexUrl },
          { '@type': 'ListItem', position: 3, name: params.title, item: pageUrl },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: meta.htmlLang,
        isPartOf: { '@id': `${pageUrl}#article` },
        mainEntity: params.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: {
            '@type': 'Answer',
            text: item.a,
          },
        })),
      },
    ],
  };
}

export function buildGuideIndexJsonLd(params: {
  locale: GuideLocaleCode;
  title: string;
  description: string;
  guidesLabel: string;
  items: Array<{ name: string; url: string }>;
}) {
  const meta = PAGE_LOCALES[params.locale];
  const homeUrl = canonicalUrl(meta.path);
  const pageUrl = canonicalUrl(localizedSubpath(params.locale, '/guides'));
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'CollectionPage',
        '@id': `${pageUrl}#collection`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        inLanguage: meta.htmlLang,
        isPartOf: { '@id': `${SITE_URL}/#website` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        mainEntity: {
          '@type': 'ItemList',
          itemListElement: params.items.map((item, idx) => ({
            '@type': 'ListItem',
            position: idx + 1,
            name: item.name,
            url: item.url,
          })),
        },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: homeUrl },
          { '@type': 'ListItem', position: 2, name: params.guidesLabel, item: pageUrl },
        ],
      },
    ],
  };
}

export const DEFAULT_DATASET_LICENSE = 'https://creativecommons.org/licenses/by/4.0/';

export interface ToolDatasetRef {
  slug: string;
  name: string;
  description: string;
  dateModified: string;
  officialSources: string[];
  license?: string;
  inLanguage?: string[];
  jsonPath?: string;
  markdownPath?: string;
}

export interface DatasetJsonLdParams {
  slug: string;
  name: string;
  description: string;
  datePublished?: string;
  dateModified: string;
  officialSources: string[];
  license?: string;
  inLanguage?: string[];
  keywords?: string[];
  variableMeasured?: string[];
  spatialCoverage?: string;
  temporalCoverage?: string;
  jsonPath?: string;
  markdownPath?: string;
  catalogLabel?: string;
  faqs?: Array<{ q: string; a: string }>;
}

export interface DataCatalogItemRef {
  slug: string;
  name: string;
  description: string;
  dateModified: string;
  officialSources?: string[];
  license?: string;
  inLanguage?: string[];
  jsonPath?: string;
  markdownPath?: string;
}

export interface DataCatalogJsonLdParams {
  title: string;
  description: string;
  dateModified: string;
  license?: string;
  catalogLabel?: string;
  datasets: DataCatalogItemRef[];
}

function buildDatasetNode(ref: {
  slug: string;
  name: string;
  description: string;
  datePublished?: string;
  dateModified: string;
  officialSources?: string[];
  license?: string;
  inLanguage?: string[];
  keywords?: string[];
  variableMeasured?: string[];
  spatialCoverage?: string;
  temporalCoverage?: string;
  jsonPath?: string;
  markdownPath?: string;
  includeCatalogRef?: boolean;
}) {
  const datasetPageUrl = canonicalUrl(`/datasets/${ref.slug}`);
  const datasetJsonUrl = canonicalUrl(ref.jsonPath || `/datasets/${ref.slug}.json`);
  const datasetMdUrl = canonicalUrl(ref.markdownPath || `/datasets/${ref.slug}.md`);
  const catalogUrl = canonicalUrl('/datasets');

  return {
    '@type': 'Dataset',
    '@id': `${datasetPageUrl}#dataset`,
    url: datasetPageUrl,
    name: ref.name,
    description: ref.description,
    license: ref.license || DEFAULT_DATASET_LICENSE,
    isAccessibleForFree: true,
    ...(ref.datePublished ? { datePublished: ref.datePublished } : {}),
    dateModified: ref.dateModified,
    inLanguage: ref.inLanguage || ['en', 'zh-CN'],
    creator: { '@id': `${SITE_URL}/#organization` },
    publisher: { '@id': `${SITE_URL}/#organization` },
    ...(ref.includeCatalogRef
      ? { includedInDataCatalog: { '@id': `${catalogUrl}#datacatalog` } }
      : {}),
    ...(ref.spatialCoverage
      ? { spatialCoverage: { '@type': 'Place', name: ref.spatialCoverage } }
      : {}),
    ...(ref.temporalCoverage ? { temporalCoverage: ref.temporalCoverage } : {}),
    ...(ref.keywords && ref.keywords.length > 0 ? { keywords: ref.keywords } : {}),
    ...(ref.variableMeasured && ref.variableMeasured.length > 0
      ? { variableMeasured: ref.variableMeasured }
      : {}),
    ...(ref.officialSources && ref.officialSources.length > 0
      ? { citation: ref.officialSources }
      : {}),
    distribution: [
      {
        '@type': 'DataDownload',
        encodingFormat: 'application/json',
        contentUrl: datasetJsonUrl,
      },
      {
        '@type': 'DataDownload',
        encodingFormat: 'text/markdown',
        contentUrl: datasetMdUrl,
      },
    ],
  };
}

export function buildToolJsonLd(params: {
  locale: ToolLocaleCode;
  slug?: string;
  routePath?: string;
  title: string;
  description: string;
  datePublished?: string;
  dateModified: string;
  toolsLabel: string;
  featureList?: string[];
  dataset?: ToolDatasetRef;
  faqs: Array<{ q: string; a: string }>;
}) {
  const meta = PAGE_LOCALES[params.locale];
  const homeUrl = canonicalUrl(meta.path);
  const indexUrl = canonicalUrl(localizedSubpath(params.locale, '/tools'));
  const resolvedRoutePath = params.routePath
    ? params.routePath
    : params.slug
      ? `/tools/${params.slug}`
      : '/tools';
  const pageUrl = canonicalUrl(localizedSubpath(params.locale, resolvedRoutePath));
  const datasetNode = params.dataset ? buildDatasetNode(params.dataset) : null;

  const webAppNode: Record<string, unknown> = {
    '@type': 'WebApplication',
    '@id': `${pageUrl}#webapp`,
    url: pageUrl,
    name: params.title,
    description: params.description,
    applicationCategory: 'TravelApplication',
    operatingSystem: 'All',
    browserRequirements:
      'Works client-side with zero trackers; verified summary tables render in static HTML.',
    inLanguage: meta.htmlLang,
    ...(params.datePublished ? { datePublished: params.datePublished } : {}),
    dateModified: params.dateModified,
    ...(params.featureList && params.featureList.length > 0
      ? { featureList: params.featureList }
      : {}),
    ...(datasetNode ? { isBasedOn: { '@id': datasetNode['@id'] } } : {}),
    isPartOf: { '@id': `${SITE_URL}/#website` },
    publisher: { '@id': `${SITE_URL}/#organization` },
    offers: {
      '@type': 'Offer',
      price: '0',
      priceCurrency: 'USD',
    },
  };

  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      webAppNode,
      ...(datasetNode ? [datasetNode] : []),
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: homeUrl },
          { '@type': 'ListItem', position: 2, name: params.toolsLabel, item: indexUrl },
          { '@type': 'ListItem', position: 3, name: params.title, item: pageUrl },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: meta.htmlLang,
        isPartOf: { '@id': `${pageUrl}#webapp` },
        mainEntity: params.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: {
            '@type': 'Answer',
            text: item.a,
          },
        })),
      },
    ],
  };
}

export function buildDatasetJsonLd(params: DatasetJsonLdParams) {
  const catalogUrl = canonicalUrl('/datasets');
  const pageUrl = canonicalUrl(`/datasets/${params.slug}`);
  const catalogLabel = params.catalogLabel || 'Open Datasets';
  const datasetNode = buildDatasetNode({
    ...params,
    spatialCoverage: params.spatialCoverage || 'China',
    includeCatalogRef: true,
  });

  const graph: Array<Record<string, unknown>> = [
    ...sharedGraphNodes(),
    datasetNode,
    {
      '@type': 'WebPage',
      '@id': `${pageUrl}#webpage`,
      url: pageUrl,
      name: params.name,
      description: params.description,
      inLanguage: 'en',
      dateModified: params.dateModified,
      isPartOf: { '@id': `${SITE_URL}/#website` },
      mainEntity: { '@id': `${pageUrl}#dataset` },
      publisher: { '@id': `${SITE_URL}/#organization` },
    },
    {
      '@type': 'BreadcrumbList',
      '@id': `${pageUrl}#breadcrumb`,
      itemListElement: [
        { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
        { '@type': 'ListItem', position: 2, name: catalogLabel, item: catalogUrl },
        { '@type': 'ListItem', position: 3, name: params.name, item: pageUrl },
      ],
    },
  ];

  if (params.faqs && params.faqs.length > 0) {
    graph.push({
      '@type': 'FAQPage',
      '@id': `${pageUrl}#faq`,
      inLanguage: 'en',
      isPartOf: { '@id': `${pageUrl}#webpage` },
      mainEntity: params.faqs.map((item) => ({
        '@type': 'Question',
        name: item.q,
        acceptedAnswer: {
          '@type': 'Answer',
          text: item.a,
        },
      })),
    });
  }

  return {
    '@context': 'https://schema.org',
    '@graph': graph,
  };
}

export function buildDataCatalogJsonLd(params: DataCatalogJsonLdParams) {
  const catalogUrl = canonicalUrl('/datasets');
  const catalogLabel = params.catalogLabel || 'Open Datasets';

  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'DataCatalog',
        '@id': `${catalogUrl}#datacatalog`,
        url: catalogUrl,
        name: params.title,
        description: params.description,
        license: params.license || DEFAULT_DATASET_LICENSE,
        isAccessibleForFree: true,
        inLanguage: ['en', 'zh-CN'],
        dateModified: params.dateModified,
        publisher: { '@id': `${SITE_URL}/#organization` },
        isPartOf: { '@id': `${SITE_URL}/#website` },
        dataset: params.datasets.map((item) => buildDatasetNode(item)),
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${catalogUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: catalogLabel, item: catalogUrl },
        ],
      },
    ],
  };
}

export function buildToolsIndexJsonLd(params: {
  locale: ToolLocaleCode;
  title: string;
  description: string;
  toolsLabel: string;
  items: Array<{ name: string; url: string }>;
}) {
  const meta = PAGE_LOCALES[params.locale];
  const homeUrl = canonicalUrl(meta.path);
  const pageUrl = canonicalUrl(localizedSubpath(params.locale, '/tools'));
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'CollectionPage',
        '@id': `${pageUrl}#collection`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        inLanguage: meta.htmlLang,
        isPartOf: { '@id': `${SITE_URL}/#website` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        mainEntity: {
          '@type': 'ItemList',
          itemListElement: params.items.map((item, idx) => ({
            '@type': 'ListItem',
            position: idx + 1,
            name: item.name,
            url: item.url,
          })),
        },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: homeUrl },
          { '@type': 'ListItem', position: 2, name: params.toolsLabel, item: pageUrl },
        ],
      },
    ],
  };
}

export function buildCollectionJsonLd(params: {
  path: string;
  title: string;
  description: string;
  sectionLabel: string;
  items: Array<{ name: string; url: string }>;
}) {
  const pageUrl = canonicalUrl(params.path);
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'CollectionPage',
        '@id': `${pageUrl}#collection`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        inLanguage: 'en',
        isPartOf: { '@id': `${SITE_URL}/#website` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        mainEntity: {
          '@type': 'ItemList',
          itemListElement: params.items.map((item, idx) => ({
            '@type': 'ListItem',
            position: idx + 1,
            name: item.name,
            url: item.url,
          })),
        },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: params.sectionLabel, item: pageUrl },
        ],
      },
    ],
  };
}

export function buildCityJsonLd(params: {
  slug: string;
  cityEn: string;
  cityZh: string;
  title: string;
  description: string;
  attractions: string[];
}) {
  const pageUrl = canonicalUrl(`/cities/${params.slug}`);
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'TouristDestination',
        '@id': `${pageUrl}#destination`,
        url: pageUrl,
        name: params.cityEn,
        alternateName: params.cityZh,
        description: params.description,
        containedInPlace: {
          '@type': 'Country',
          name: 'China',
        },
        touristType: 'International visitors',
        includesAttraction: params.attractions.slice(0, 12).map((name) => ({
          '@type': 'TouristAttraction',
          name,
        })),
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Cities', item: canonicalUrl('/cities') },
          { '@type': 'ListItem', position: 3, name: params.cityEn, item: pageUrl },
        ],
      },
    ],
  };
}

export function buildAttractionTicketJsonLd(params: {
  slug: string;
  nameEn: string;
  nameZh: string;
  cityEn: string;
  title: string;
  description: string;
  dateModified: string;
  officialUrl: string;
  faqs: Array<{ q: string; a: string }>;
}) {
  const pageUrl = canonicalUrl(`/tickets/${params.slug}`);
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'TouristAttraction',
        '@id': `${pageUrl}#attraction`,
        url: pageUrl,
        name: params.nameEn,
        alternateName: params.nameZh,
        description: params.description,
        sameAs: params.officialUrl,
        containedInPlace: {
          '@type': 'City',
          name: params.cityEn,
        },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Tickets', item: canonicalUrl('/tickets') },
          { '@type': 'ListItem', position: 3, name: params.nameEn, item: pageUrl },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: 'en',
        mainEntity: params.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: { '@type': 'Answer', text: item.a },
        })),
      },
    ],
  };
}

export function buildCompareJsonLd(params: {
  slug: string;
  title: string;
  description: string;
  dateModified: string;
  faqs: Array<{ q: string; a: string }>;
}) {
  const pageUrl = canonicalUrl(`/compare/${params.slug}`);
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'Article',
        '@id': `${pageUrl}#article`,
        url: pageUrl,
        headline: params.title,
        description: params.description,
        inLanguage: 'en',
        datePublished: '2026-12-23',
        dateModified: params.dateModified,
        author: { '@id': `${SITE_URL}/#organization` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        isPartOf: { '@id': `${SITE_URL}/#website` },
        mainEntityOfPage: pageUrl,
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Compare', item: canonicalUrl('/compare') },
          { '@type': 'ListItem', position: 3, name: params.title, item: pageUrl },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: 'en',
        isPartOf: { '@id': `${pageUrl}#article` },
        mainEntity: params.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: { '@type': 'Answer', text: item.a },
        })),
      },
    ],
  };
}

export function buildConciergeJsonLd(params: {
  title: string;
  description: string;
  dateModified: string;
  faqs: Array<{ q: string; a: string }>;
  tiers: Array<{ name: string; priceUsd: string; description: string }>;
}) {
  const pageUrl = canonicalUrl('/concierge');
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'Service',
        '@id': `${pageUrl}#service`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        serviceType: 'Bilingual Remote Travel Concierge (Mainland China)',
        areaServed: {
          '@type': 'Country',
          name: 'China',
        },
        provider: { '@id': `${SITE_URL}/#organization` },
        offers: params.tiers.map((tier) => ({
          '@type': 'Offer',
          name: tier.name,
          description: tier.description,
          price: tier.priceUsd,
          priceCurrency: 'USD',
          url: pageUrl,
        })),
      },
      {
        '@type': 'WebPage',
        '@id': `${pageUrl}#webpage`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        inLanguage: 'en',
        dateModified: params.dateModified,
        isPartOf: { '@id': `${SITE_URL}/#website` },
        about: { '@id': `${pageUrl}#service` },
        publisher: { '@id': `${SITE_URL}/#organization` },
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Remote Concierge', item: pageUrl },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: 'en',
        isPartOf: { '@id': `${pageUrl}#webpage` },
        mainEntity: params.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: { '@type': 'Answer', text: item.a },
        })),
      },
    ],
  };
}
