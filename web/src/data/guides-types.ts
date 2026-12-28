export const GUIDE_SLUGS = [
  'alipay-wechat-pay-china',
  'china-visa-free-240-hour-transit',
  'book-china-attractions-foreign-passport',
  'china-high-speed-train-12306',
  'didi-taxi-metro-china',
  'china-esim-internet-guide',
  'china-food-allergy-diet-cards',
  'china-emergency-numbers-embassies',
] as const;

export type GuideSlug = (typeof GUIDE_SLUGS)[number];
export type GuideLocale = 'en' | 'ja' | 'ko' | 'fr' | 'es' | 'ru' | 'de' | 'ar';
export type ToolLocale = 'en' | 'zh' | 'ja' | 'ko' | 'fr' | 'es' | 'ru' | 'de' | 'ar';

export interface GuideTable {
  caption?: string;
  headers: string[];
  rows: string[][];
}

export interface GuideSubsection {
  heading: string;
  paragraphs: string[];
  bullets?: string[];
}

export interface GuideSection {
  heading: string;
  paragraphs: string[];
  bullets?: string[];
  table?: GuideTable;
  subsections?: GuideSubsection[];
}

export interface GuideSource {
  label: string;
  url: string;
}

export interface GuideFaq {
  q: string;
  a: string;
}

export interface GuideEntry {
  slug: GuideSlug;
  category: 'entry' | 'money' | 'transport' | 'planning' | 'daily' | 'safety';
  categoryLabel: string;
  seoTitle: string;
  seoDescription: string;
  title: string;
  summary: string;
  verifiedAnswer: string;
  appliesTo: string;
  sources: GuideSource[];
  sections: GuideSection[];
  faqs: GuideFaq[];
  relatedTool?: {
    href: string;
    label: string;
    desc: string;
  };
  embedAllergyWidget?: boolean;
  highRiskPolicy?: boolean;
}

export interface GuideUiStrings {
  locale: GuideLocale;
  guidesLabel: string;
  toolsLabel: string;
  homeLabel: string;
  indexTitle: string;
  indexDescription: string;
  indexEyebrow: string;
  indexHeading: string;
  indexLede: string;
  indexMdNote: string;
  verifiedSummaryHeading: string;
  lastVerifiedLabel: string;
  appliesToLabel: string;
  officialSourcesLabel: string;
  readGuideLabel: string;
  mdMirrorLabel: string;
  relatedToolLabel: string;
  faqHeading: string;
  backToGuides: string;
  otherGuidesHeading: string;
  earlyAccessHeading: string;
  earlyAccessBody: string;
  earlyAccessCta: string;
  methodologyLinkLabel: string;
  reviewNote: string;
  categories: Record<GuideEntry['category'], string>;
}
