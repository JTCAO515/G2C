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
export const ICP_FILING_NUMBER = '粤ICP备2026210160号-2A';
export const SUPPORT_EMAIL = 'admin@go2china.space';
export const PARTNERSHIP_EMAIL = 'hello@go2china.space';

export const LOCALE_CODES = ['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'ar'] as const;
export type LocaleCode = (typeof LOCALE_CODES)[number];

export interface LocaleMeta {
  code: LocaleCode;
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

// Keep select option order aligned with the existing web/i18n.js test expectations.
export const SELECT_LOCALE_ORDER: LocaleCode[] = ['en', 'zh', 'ru', 'es', 'ar', 'fr', 'ja', 'ko'];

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

export const GUIDE_LOCALES = ['en', 'ja', 'ko', 'fr', 'es', 'ru', 'ar'] as const;
export type GuideLocaleCode = (typeof GUIDE_LOCALES)[number];

export const TOOL_LOCALES = ['en', 'ja', 'ko'] as const;
export type ToolLocaleCode = (typeof TOOL_LOCALES)[number];

export function localizedSubpath(locale: GuideLocaleCode, subpath: string): string {
  const clean = subpath.startsWith('/') ? subpath : `/${subpath}`;
  return locale === 'en' ? clean : `/${locale}${clean}`;
}

export function alternateLinksForSubpath(
  subpath: string,
  locales: readonly GuideLocaleCode[] = GUIDE_LOCALES,
) {
  return [
    ...locales.map((code) => ({
      hreflang: LOCALES[code].hreflang,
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
        // The iOS App currently ships 7 languages (en, zh-Hans, ja, ko, fr, es, ru);
        // the website includes Arabic (ar) as an 8th localized landing route.
        inLanguage: ['en', 'zh-Hans', 'ja', 'ko', 'fr', 'es', 'ru'],
        creator: {
          '@type': 'Organization',
          '@id': PARENT_ORG_ID,
          name: PARENT_ORG_NAME,
          url: PARENT_ORG_URL,
        },
        publisher: { '@id': `${SITE_URL}/#organization` },
        featureList: [
          'Decision cards with one recommendation, two reasons and one trade-off',
          'Trip planner with Today, Itinerary and Map views',
          'Chinese driver address cards and menu ordering cards',
          'Verified Alipay & Weixin Pay foreign-card fee calculator and 12306 rail guides',
          'Translation and scanning tools',
          'User-controlled travel memory separating personal allergies and companion preferences',
          'Links to DiDi, Amap, 12306 and Trip.com where bookings and payments happen',
        ],
        offers: {
          '@type': 'Offer',
          price: '0',
          priceCurrency: 'USD',
          availability: 'https://schema.org/PreOrder',
          url: `${SITE_URL}/#early-access`,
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
  const meta = LOCALES[params.locale];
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
  const meta = LOCALES[params.locale];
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

export function buildToolJsonLd(params: {
  locale: ToolLocaleCode;
  slug: string;
  title: string;
  description: string;
  dateModified: string;
  toolsLabel: string;
  faqs: Array<{ q: string; a: string }>;
}) {
  const meta = LOCALES[params.locale];
  const homeUrl = canonicalUrl(meta.path);
  const indexUrl = canonicalUrl(localizedSubpath(params.locale, '/tools'));
  const pageUrl = canonicalUrl(localizedSubpath(params.locale, `/tools/${params.slug}`));
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedGraphNodes(),
      {
        '@type': 'WebApplication',
        '@id': `${pageUrl}#webapp`,
        url: pageUrl,
        name: params.title,
        description: params.description,
        applicationCategory: 'TravelApplication',
        operatingSystem: 'All',
        browserRequirements: 'Requires JavaScript for interactive calculation; summary table available in static HTML.',
        inLanguage: meta.htmlLang,
        dateModified: params.dateModified,
        isPartOf: { '@id': `${SITE_URL}/#website` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        offers: {
          '@type': 'Offer',
          price: '0',
          priceCurrency: 'USD',
        },
      },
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

export function buildToolsIndexJsonLd(params: {
  locale: ToolLocaleCode;
  title: string;
  description: string;
  toolsLabel: string;
  items: Array<{ name: string; url: string }>;
}) {
  const meta = LOCALES[params.locale];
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
