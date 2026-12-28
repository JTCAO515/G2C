export interface DecideOption {
  id: 'city' | 'hotel';
  tabLabel: string;
  image: string;
  imageAlt: string;
  kicker: string;
  title: string;
  summary: string;
  reasons: [string, string];
  tradeoff: string;
  meta: string;
}

export interface TripStop {
  timeNormal: string;
  timeLate: string;
  title: string;
  detail: string;
}

export interface DishOption {
  id: string;
  label: string;
  priceHint: string;
  zh: string;
}

export interface MemoryItem {
  id: string;
  scope: 'self' | 'companion' | 'allergy';
  scopeLabel: string;
  text: string;
  note: string;
}

export interface PickItem {
  cat: 'hotels' | 'food' | 'sights';
  image: string;
  imageAlt: string;
  badge: string;
  title: string;
  summary: string;
  meta: string;
}

export interface LocaleCopy {
  code: 'en' | 'zh' | 'ja' | 'ko' | 'fr' | 'es' | 'ru' | 'de' | 'ar';
  seo: {
    title: string;
    description: string;
    ogTitle: string;
    ogDescription: string;
  };
  nav: {
    guides: string;
    tools: string;
    tour: string;
    toolkit: string;
    trust: string;
    methodology: string;
    faq: string;
    signIn: string;
    resumeChat: string;
    menu: string;
  };
  postcard: {
    badge: string;
    textBefore: string;
    textAfter: string;
    cta: string;
  };
  hero: {
    eyebrow: string;
    title: string;
    lede: string;
    primaryCta: string;
    secondaryCta: string;
    note: string;
    definition: string;
    tabDecide: string;
    tabDriver: string;
    decideKicker: string;
    decideTitle: string;
    decideSummary: string;
    decideReasons: [string, string];
    decideTradeoff: string;
    decideMeta: string;
    driverLabel: string;
    driverBig: string;
    driverAddr: string;
    driverEn: string;
    driverMeta: string;
  };
  workbench: {
    eyebrow: string;
    title: string;
    lede: string;
    tabs: {
      decide: string;
      trips: string;
      street: string;
      memory: string;
    };
    decide: {
      heading: string;
      body: string;
      reasonLabel: string;
      tradeoffLabel: string;
      options: [DecideOption, DecideOption];
    };
    trips: {
      heading: string;
      body: string;
      views: { today: string; itinerary: string; map: string };
      shiftLabel: string;
      resetLabel: string;
      cityTitle: string;
      dayMeta: string;
      stops: TripStop[];
      itineraryTitle: string;
      itineraryRows: Array<{ day: string; title: string; meta: string }>;
      mapCaption: string;
    };
    street: {
      heading: string;
      body: string;
      menuTitle: string;
      orderPrefix: string;
      orderEmpty: string;
      dishes: DishOption[];
      driverTitle: string;
      driverBtn: string;
      driverHint: string;
      driverClose: string;
      flipTitle: string;
      flipBtn: string;
      flipPhraseZh: string;
      flipPhraseSub: string;
    };
    memory: {
      heading: string;
      body: string;
      withdraw: string;
      restore: string;
      items: MemoryItem[];
    };
  };
  toolkit: {
    eyebrow: string;
    title: string;
    lede: string;
    tools: Array<{ id: string; name: string; desc: string }>;
    boundaryNote: string;
    picksTitle: string;
    picksCity: string;
    picksTabs: { all: string; hotels: string; food: string; sights: string };
    picks: PickItem[];
  };
  trust: {
    eyebrow: string;
    title: string;
    lede: string;
    cards: Array<{ id: 'facts' | 'memory' | 'street'; title: string; body: string; linkLabel?: string; linkHref?: string }>;
  };
  ea: {
    title: string;
    lede: string;
    step1Label: string;
    step2Label: string;
    nameLabel: string;
    emailLabel: string;
    sourceLabel: string;
    sourcePh: string;
    countryLabel: string;
    optional: string;
    whenLabel: string;
    destLabel: string;
    otherLabel: string;
    otherPh: string;
    needsLabel: string;
    noteLabel: string;
    abroadConsent: string;
    abroadBad: string;
    policyBefore: string;
    policyLink: string;
    policyAfter: string;
    nextBtn: string;
    backBtn: string;
    submitNowBtn: string;
    submitBtn: string;
    msgBad: string;
    msgSending: string;
    msgOk: string;
    msgFail: string;
    msgFailAlt: string;
    optSource: string[];
    optWhen: string[];
    optDest: string[];
    optNeeds: string[];
  };
  faq: {
    title: string;
    items: Array<{ q: string; a: string }>;
  };
  reviewNotice?: string;
  footer: {
    tagline: string;
    companyName: string;
    companyAddress: string;
    credits: string;
    privacy: string;
    methodology: string;
    langsLabel: string;
  };
}
