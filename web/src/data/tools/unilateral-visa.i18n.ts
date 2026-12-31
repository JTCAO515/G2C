// T02: 9-language i18n dictionary for China 30-Day Visa-Free Eligibility Checker (50 Countries, Bilateral & Hainan).
// Strict Record<ToolLocale, UnilateralVisaCopy>: zero English leakage, Arabic RTL ← arrows, non-legal-advice disclaimer.
import type { ToolLocale } from '../guides-types';
import type { UnilateralVisaStatus } from '../../lib/unilateral-visa';

export interface UnilateralOutcomeCopy {
  badge: string;
  title: string;
  body: string;
}

export interface UnilateralVisaCopy {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  lastVerifiedLabel: string;
  stepCountry: string;
  countryPlaceholder: string;
  otherOption: string;
  stepPassport: string;
  passportOrdinary: string;
  passportDiplomatic: string;
  passportEmergency: string;
  stepPurpose: string;
  purposeAllowed: string;
  purposeRestricted: string;
  stepEntryDate: string;
  stepStayDays: string;
  daysUnit: string;
  stepPrior180: string;
  prior180Hint: string;
  checkBtn: string;
  exportIcsBtn: string;
  icsHint: string;
  clockStartLabel: string;
  exitDeadlineLabel: string;
  validUntilLabel: string;
  validFromLabel: string;
  openEndedLabel: string;
  bilateralQuotaFmt: string; // {total} {remaining}
  also240hHint: string;
  alsoHainanHint: string;
  open240hToolBtn: string;
  outcomes: Record<UnilateralVisaStatus, UnilateralOutcomeCopy>;
  disclaimerHeading: string;
  disclaimerBody: string;
  sourceLabels: Record<string, string>;
  policyTableHeading: string;
  policyTableHeaders: [string, string, string, string, string];
  policyTableRows: Array<[string, string, string, string, string]>;
  countriesTableHeading: string;
  countriesTableHeaders: [string, string];
  regionHeaders: {
    europe_35: string;
    asia_7: string;
    americas_6: string;
    oceania_2: string;
  };
  bruneiNote: string;
  ukCaNote: string;
  relatedHeading: string;
  relatedDesc: string;
  relatedTransitBtn: string;
  relatedGuideBtn: string;
  faqs: Array<{ q: string; a: string }>;
}

export const UNILATERAL_VISA_I18N: Record<ToolLocale, UnilateralVisaCopy> = {
  en: {
    seoTitle: 'China 30-Day Visa-Free Checker (50 Countries, 2028) — Go2China',
    seoDesc:
      'Check if your passport qualifies for China’s 50-country 30-day unilateral visa-free policy (extended to Dec 2028), bilateral treaties, or Hainan 30-day entry.',
    eyebrow: '50-country 30-day checker · NIA / MFA verified',
    heading: 'China 30-day visa-free eligibility checker (50 countries)',
    answerFirst:
      'China’s 30-day unilateral visa-free policy covers 50 countries (49 extended through 31 December 2028, including the UK & Canada from 17 February 2026, plus Brunei with no fixed end date) via all open ports with round-trip tickets allowed. Separate permanent bilateral treaties (30 days / 90 in 180 days) and Hainan’s expanded 81-country 30-day policy apply to additional nationalities.',
    lastVerifiedLabel: 'Rules verified',
    stepCountry: '1. Passport issuing country or territory',
    countryPlaceholder: 'Choose a passport country…',
    otherOption: 'Other passport (not listed in verified matrix)',
    stepPassport: '2. Passport type',
    passportOrdinary: 'Ordinary passport (standard tourist/business passport)',
    passportDiplomatic: 'Diplomatic / Service / Official passport',
    passportEmergency: 'Emergency / Temporary travel document / BNO / ETD',
    stepPurpose: '3. Main purpose of entry',
    purposeAllowed: 'Tourism, business, family visit, exchange, or transit',
    purposeRestricted: 'Work, long-term study, journalism, or residency',
    stepEntryDate: '4. Planned entry date (optional for 30-day exit deadline .ics)',
    stepStayDays: '5. Planned stay length (days)',
    daysUnit: 'days',
    stepPrior180: '6. Prior visa-free days in China during last 180 days (for bilateral treaties)',
    prior180Hint: 'Used to check typical 90-days-per-180-days bilateral cumulative limits (e.g., Singapore, Thailand, Malaysia, UAE).',
    checkBtn: 'Check 30-day eligibility',
    exportIcsBtn: 'Export 30-day exit deadline (.ics)',
    icsHint: '30-day stay counts from the day after entry through 23:59 Beijing time (UTC+8) on day 30.',
    clockStartLabel: 'Day 1 starts',
    exitDeadlineLabel: 'Latest exit (day 30)',
    validUntilLabel: 'Policy valid through',
    validFromLabel: 'Effective from',
    openEndedLabel: 'No fixed end date published',
    bilateralQuotaFmt: 'Estimated 180-day total: {total} / 90 days (remaining after trip: {remaining} days)',
    also240hHint: 'Also eligible for 240-hour (10-day) transit via 65 open ports.',
    alsoHainanHint: 'Hainan Province 30-day regional visa-free entry also applies (Hainan only).',
    open240hToolBtn: 'Open 240-hour transit & 65-port validator',
    outcomes: {
      invalid_input: {
        badge: 'Check input',
        title: 'Select a country and valid stay length (1–365 days)',
        body: 'Choose your passport issuing country and enter a stay duration between 1 and 365 days to evaluate eligibility.',
      },
      visa_or_consulate_required_passport: {
        badge: 'Consulate check required',
        title: 'Non-ordinary travel documents are excluded from unilateral visa-free rules',
        body: 'China’s 30-day unilateral visa-free policy applies ONLY to ordinary passports. Holders of diplomatic, service, emergency/temporary passports, ETDs, or BNO documents must verify visa requirements directly with a Chinese embassy or consulate.',
      },
      visa_or_consulate_required_purpose: {
        badge: 'Visa required before travel',
        title: 'Work, study, or journalism requires a Chinese visa in advance',
        body: 'Visa-free entry covers only business, tourism, family/friend visits, exchanges, and transit. Paid employment, degree study, journalism, and permanent settlement require prior approval and the appropriate visa.',
      },
      unilateral_30d_eligible: {
        badge: '30-day unilateral visa-free',
        title: 'Eligible for 30-day unilateral visa-free entry (extended to 2028-12-31)',
        body: 'Ordinary passport holders may enter China via any open air, land, or sea port for up to 30 days (round-trip flights allowed, no third-country onward ticket needed). Complete the free official NIA arrival card before landing.',
      },
      unilateral_brunei_open_ended: {
        badge: '30-day unilateral (open-ended)',
        title: 'Brunei ordinary passport: 30-day visa-free (no fixed end date published)',
        body: 'Brunei ordinary passport holders qualify for 30-day visa-free entry for tourism, business, family visits, exchanges, and transit. NIA currently sets no end date for Brunei, though travelers should confirm current notices before flying.',
      },
      unilateral_over_30d_visa_required: {
        badge: 'Exceeds 30-day limit',
        title: 'Stay exceeds 30 days — apply for a Chinese visa before travel',
        body: 'Your passport is on China’s 50-country unilateral list, but your planned stay exceeds the 30-day cap per entry. Apply for an appropriate visa at a Chinese Visa Application Service Center before departure.',
      },
      bilateral_mutual_check_180d: {
        badge: 'Bilateral mutual visa-free',
        title: 'Covered by a bilateral mutual visa-free agreement (verify treaty cap)',
        body: 'China maintains a bilateral ordinary-passport mutual visa-free treaty with this country (typically up to 30 days per stay and 90 days within any 180-day period). Confirm the exact bilateral treaty terms on China Consular Service (cs.mfa.gov.cn) before traveling.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: 'Treaty limit exceeded',
        title: 'Exceeds typical 30-day single stay or 90-in-180-day bilateral cap',
        body: 'Bilateral mutual visa-free agreements typically cap stays at 30 days per entry and 90 cumulative days within any 180-day rolling window. Apply for a visa or verify your exact treaty clause with a Chinese embassy.',
      },
      transit_240h_fallback: {
        badge: 'Use 240h transit or visa',
        title: 'Not on the 30-day unilateral list — check 240-hour (10-day) visa-free transit',
        body: 'This passport is not on China’s 50-country 30-day unilateral list, but it qualifies for 240-hour (10-day) visa-free transit across 65 open ports in 24 provinces when flying A → Mainland China → B (third country/region). For round-trips or stays over 10 days, apply for a visa.',
      },
      hainan_regional_only: {
        badge: 'Hainan 30-day regional only',
        title: 'Eligible for Hainan Province 30-day visa-free entry (mainland requires a visa)',
        body: 'Under NIA’s expanded Hainan 30-day regional policy (81 dedicated countries effective 18 December 2026), ordinary passport holders may visit Hainan Province only for up to 30 days. Traveling onward to other mainland provinces requires a Chinese visa.',
      },
      check_official_embassy: {
        badge: 'Verify with embassy / MFA',
        title: 'Not in Go2China’s verified exemption sets — confirm on cs.mfa.gov.cn',
        body: 'This nationality is not in our verified 50-country unilateral, representative bilateral, or 57-country 240-hour lists. Check the MFA Consular Service Network or your nearest Chinese embassy for current visa or treaty rules.',
      },
    },
    disclaimerHeading: 'Informational reference — not legal or immigration advice',
    disclaimerBody:
      'Summarized from official MFA and NIA notices for trip planning only. Final entry permission, stay calculations, and document checks are decided solely by China Immigration Inspection officers at the port of entry (24/7 NIA hotline: 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        'MFA Notice: 49-Country 30-Day Unilateral Visa-Free Extended to 2028-12-31',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        'NIA Announcement: Extension of 30-Day Unilateral Policy (2026-12-01)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'NIA FAQ: 50-Country Unilateral Visa-Free Rules (incl. Brunei)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'NIA English Portal: Unilateral Visa-Free Entry Policy',
      'https://cs.mfa.gov.cn/': 'China Consular Service Network (MFA Bilateral Treaty Registry)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA: 57-Country 240-Hour Visa-Free Transit Policy',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'NIA English Portal: Hainan 30-Day Regional Visa-Free Policy',
    },
    policyTableHeading: 'Verified China visa-free entry pathways (2026–2028)',
    policyTableHeaders: ['Pathway', 'Coverage', 'Max stay', 'End date', 'Key condition'],
    policyTableRows: [
      ['Unilateral visa-free (extended)', '49 countries (incl. UK & Canada from 2026-02-17)', '30 days / entry', '2028-12-31', 'Ordinary passport, all open ports, round-trip OK'],
      ['Unilateral visa-free (Brunei)', '1 country (Brunei)', '30 days / entry', 'No fixed end date', 'Ordinary passport, verify NIA notice pre-flight'],
      ['Bilateral mutual treaties', 'Singapore, Thailand, Malaysia, UAE, Kazakhstan, etc.', 'Typically 30 days', 'Permanent treaty', 'Typically max 90 days in any 180-day window'],
      ['Hainan regional visa-free', '81 dedicated countries (108 combined, eff. 2026-12-18)', '30 days', 'Active policy', 'Hainan Province only; cannot leave Hainan without visa'],
      ['240-hour visa-free transit', '57 countries (NIA 2026-08-20 list)', '10 days (240h)', 'Active policy', '65 open ports in 24 provinces + A → CN → B ticket'],
    ],
    countriesTableHeading: 'All 50 countries in China’s 30-day unilateral visa-free policy',
    countriesTableHeaders: ['Region', 'Eligible countries (50)'],
    regionHeaders: {
      europe_35: 'Europe (35 countries)',
      asia_7: 'Asia & Gulf (7 countries)',
      americas_6: 'Americas (6 countries)',
      oceania_2: 'Oceania (2 countries)',
    },
    bruneiNote: 'Brunei: open-ended (no fixed end date published).',
    ukCaNote: 'United Kingdom & Canada: effective 2026-02-17 through 2028-12-31.',
    relatedHeading: 'Need 240-hour transit validation or step-by-step arrival prep?',
    relatedDesc: 'Verify 65 open ports & A→CN→B third-region routing, or read our full entry guide.',
    relatedTransitBtn: 'Open 240h transit validator',
    relatedGuideBtn: 'Read China visa-free transit guide',
    faqs: [
      {
        q: 'How long is China’s 30-day unilateral visa-free policy valid?',
        a: 'On 1 December 2026, China’s MFA and NIA extended the 30-day unilateral visa-free policy for 49 countries (including the UK and Canada) through 31 December 2028. Brunei remains open-ended with no fixed end date published.',
      },
      {
        q: 'Do I need a third-country onward ticket for 30-day unilateral visa-free entry?',
        a: 'No. Unlike 240-hour visa-free transit, 30-day unilateral visa-free travelers can fly round-trip (e.g., London → Shanghai → London) and enter through any open Chinese air, land, or sea port.',
      },
      {
        q: 'How is the 30-day stay counted?',
        a: 'Under official NIA rules, the 30-day stay starts on the calendar day after entry and ends at 23:59 Beijing time on day 30. Work, study, and journalism still require a visa before arrival.',
      },
      {
        q: 'How do bilateral mutual visa-free treaties differ from unilateral entry?',
        a: 'Countries such as Singapore, Thailand, Malaysia, the UAE, and Kazakhstan have permanent bilateral agreements with China, typically allowing 30 days per entry and up to 90 cumulative days in any 180-day period.',
      },
    ],
  },
  zh: {
    seoTitle: '中国 30 天单方面免签（50 国延至 2028）与互免/海南免签速查器 — Go2China',
    seoDesc:
      '一键核查护照是否命中中国 50 国 30 天单方面免签（49 国延至 2028-12-31 + 文莱）、双边全面互免（180 天累计 90 天）、海南 30 天免签或 240 小时过境免签，并导出离境截止 .ics 日历。',
    eyebrow: '50 国 30 天免签速查 · 外交部 / NIA 核验',
    heading: '中国 30 天单方面免签与互免 / 海南免签速查器',
    answerFirst:
      '中国 30 天单方面免签现涵盖 50 国（49 国已正式延至 2028-12-31，含 2026-02-17 新增英/加，另文莱未设截止日），全国所有对外开放口岸均可往返直飞入境，无需第三国联程票。新加坡、泰国、马来西亚、阿联酋等另有永久双边互免协定（通常 30 天/次、180 天累计 90 天），海南免签已于 2026-12-18 扩容至 81 国。',
    lastVerifiedLabel: '规则核验日期',
    stepCountry: '1. 选择护照签发国家或地区',
    countryPlaceholder: '请选择护照国籍…',
    otherOption: '其他国籍（未列入本核验清单）',
    stepPassport: '2. 护照/证件类型',
    passportOrdinary: '普通护照（常规旅游/商务个人护照）',
    passportDiplomatic: '外交 / 公务 / 官员护照',
    passportEmergency: '紧急/临时旅行证件 / BNO / ETD',
    stepPurpose: '3. 来华主要事由',
    purposeAllowed: '旅游观光、经商、探亲访友、交流访问或过境',
    purposeRestricted: '工作就业、长期留学、新闻采访或定居',
    stepEntryDate: '4. 预计入境日期（选填，用于生成 30 天离境红线 .ics）',
    stepStayDays: '5. 预计停留天数',
    daysUnit: '天',
    stepPrior180: '6. 近 180 天内已免签在华天数（双边互免国累计核验）',
    prior180Hint: '用于核算新加坡、泰国、马来西亚、阿联酋等双边互免国通常适用的“任意 180 天内累计不超过 90 天”上限。',
    checkBtn: '核查 30 天免签资格',
    exportIcsBtn: '导出 30 天离境红线提醒（.ics）',
    icsHint: '30 天停留期自入境次日起算，至第 30 天北京时间（UTC+8）23:59 止。',
    clockStartLabel: '第 1 天起算日',
    exitDeadlineLabel: '最晚离境日（第 30 天）',
    validUntilLabel: '政策有效期至',
    validFromLabel: '生效起始日',
    openEndedLabel: '官方未设固定截止日',
    bilateralQuotaFmt: '近 180 天预计累计：{total} / 90 天（本次行程后剩余约 {remaining} 天）',
    also240hHint: '同时适用 57 国 240 小时（10 天）65 口岸过境免签政策。',
    alsoHainanHint: '同时适用海南省 30 天区域免签政策（仅限海南省内活动）。',
    open240hToolBtn: '前往 240 小时过境与 65 口岸校验器',
    outcomes: {
      invalid_input: {
        badge: '请检查输入',
        title: '请选择护照国籍并填写有效停留天数（1–365 天）',
        body: '请选择护照签发国并输入 1 至 365 天的停留时长以进行规则核验。',
      },
      visa_or_consulate_required_passport: {
        badge: '需向使领馆核实',
        title: '非普通护照/临时旅行证件不适用单方面免签政策',
        body: '中国 30 天单方面免签仅限持普通护照人员。外交、公务护照、临时/紧急旅行证件（ETD）或 BNO 等证件持有人须提前向中国驻外使领馆核实签证要求。',
      },
      visa_or_consulate_required_purpose: {
        badge: '需提前办妥签证',
        title: '工作、留学、新闻采访等事由必须行前办签',
        body: '免签入境仅限经商、旅游观光、探亲访友、交流访问与过境；涉及工作、长期学习、记者采访等需事先批准的活动，必须提前申请对应签证。',
      },
      unilateral_30d_eligible: {
        badge: '适用 30 天单方面免签',
        title: '符合中国 30 天单方面免签条件（已延至 2028-12-31）',
        body: '持普通护照可从中国任一对外开放海陆空口岸免签入境停留不超过 30 天，支持往返机票、无需第三国联程票。行前可通过 NIA 官方免费渠道预填电子入境卡。',
      },
      unilateral_brunei_open_ended: {
        badge: '30 天单方面免签（无固定截止日）',
        title: '文莱普通护照适用 30 天免签（官方目前未设截止日）',
        body: '文莱普通护照持有人来华经商、旅游、探亲、交流或过境可免签停留 30 天。目前官方未设终止期限，出行前建议在国家移民管理局官网复核最新公告。',
      },
      unilateral_over_30d_visa_required: {
        badge: '超过 30 天上限',
        title: '停留超过 30 天——请行前申请对应签证',
        body: '该国虽在 50 国单方面免签名单内，但您填写的停留天数已超过单次 30 天法定上限，须提前向中国签证申请服务中心申办签证。',
      },
      bilateral_mutual_check_180d: {
        badge: '双边全面互免签证',
        title: '适用中外双边普通护照互免签证协定（请核对具体条款）',
        body: '中国与该国签有长期双边普通护照互免协定（通常为单次最长 30 天、任意 180 天内累计不超过 90 天）。出行前请在中国领事服务网（cs.mfa.gov.cn）核对具体协定细则。',
      },
      bilateral_mutual_limit_exceeded: {
        badge: '超出双边累计/单次上限',
        title: '超出常见单次 30 天或 180 天内累计 90 天上限',
        body: '多数双边互免协定限制单次不超过 30 天且任意 180 天累计不超过 90 天。如需超期停留，请行前向中国驻外使领馆咨询并申办签证。',
      },
      transit_240h_fallback: {
        badge: '可改用 240h 过境或办签',
        title: '不在 50 国 30 天免签名单——建议核查 240 小时（10 天）过境免签',
        body: '该国未纳入 50 国单方面 30 天免签，但属于 57 国 240 小时过境免签范围：持 A → 中国内地 → B（第三国/地区，含港澳台）联程客票，可经 24 省 65 口岸免签停留 10 天。若往返直飞或超 10 天请提前办签。',
      },
      hainan_regional_only: {
        badge: '仅限海南省 30 天免签',
        title: '适用海南省 30 天区域免签（前往其他内地省份仍需签证）',
        body: '依据国家移民管理局 2026 年第 9 号公告（2026-12-18 生效，海南免签扩至 81 国），该国普通护照可免签入境海南省停留 30 天，活动范围仅限海南省；如需离开海南前往内地其他省市必须办妥签证。',
      },
      check_official_embassy: {
        badge: '请向中国领事服务网核实',
        title: '未在已核验免签集合中——请以 cs.mfa.gov.cn 与使领馆为准',
        body: '该国籍未列入本工具核验的 50 国单方面免签、主要双边互免及 57 国 240 小时过境清单。出行前请向中国领事服务网或就近中国使领馆确认最新免签或办签要求。',
      },
    },
    disclaimerHeading: '信息参考声明（非法律或移民意见）',
    disclaimerBody:
      '本工具严格依据中国外交部与国家移民管理局公开公告整理，仅作行程规划参考，不构成法律或移民意见。最终准予入境与否、停留期核定及查验要求均以口岸边检机关现场裁定为准（移民局 24 小时热线：12367）。',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        '外交部通知：49 国单方面免签政策延长至 2028 年 12 月 31 日',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        '国家移民管理局：对 49 国单方面免签延长公告（2026-12-01）',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        '国家移民管理局：50 国单方面免签常见问题解答（含文莱说明）',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        '国家移民管理局英文门户：单方面免签政策说明',
      'https://cs.mfa.gov.cn/': '中国领事服务网（中外互免签证协定官方名录）',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        '国家移民管理局：57 国 240 小时过境免签政策',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        '国家移民管理局：海南省 30 天免签政策官方说明',
    },
    policyTableHeading: '中国主要免签入境路径对照表（2026–2028 核验）',
    policyTableHeaders: ['政策路径', '适用范围', '单次最长停留', '有效期', '核心条件'],
    policyTableRows: [
      ['单方面免签（延长版）', '49 国（含 2026-02-17 新增英国、加拿大）', '30 天 / 次', '2028-12-31', '普通护照、全国开放口岸、可往返直飞'],
      ['单方面免签（文莱）', '1 国（文莱）', '30 天 / 次', '未设固定截止日', '普通护照，出行前核对 NIA 公告'],
      ['双边全面互免协定', '新加坡、泰国、马来西亚、阿联酋、哈萨克斯坦等', '通常 30 天', '长期双边协定', '通常任意 180 天内累计不超过 90 天'],
      ['海南区域免签', '81 个专项国家（合并达 108 国，2026-12-18 生效）', '30 天', '现行有效', '仅限海南省内活动，出岛需签证'],
      ['240 小时过境免签', '57 国（NIA 2026-08-20 名单）', '10 天（240h）', '现行有效', '24 省 65 口岸 + A → 中国内地 → B 联程票'],
    ],
    countriesTableHeading: '中国 30 天单方面免签全量 50 国分区名单',
    countriesTableHeaders: ['大区', '适用国家（50 国）'],
    regionHeaders: {
      europe_35: '欧洲（35 国）',
      asia_7: '亚洲与海湾（7 国）',
      americas_6: '美洲（6 国）',
      oceania_2: '大洋洲（2 国）',
    },
    bruneiNote: '文莱：官方目前未设固定截止日。',
    ukCaNote: '英国与加拿大：2026-02-17 起实施，现统一延至 2028-12-31。',
    relatedHeading: '需要校验 240 小时 65 口岸过境路线或行前准备？',
    relatedDesc: '使用 65 口岸跨省校验器核对 A→CN→B 航线，或查阅完整入境攻略。',
    relatedTransitBtn: '打开 240h 过境路线校验器',
    relatedGuideBtn: '阅读中国过境免签指南',
    faqs: [
      {
        q: '中国 30 天单方面免签政策有效期到什么时候？',
        a: '2026 年 12 月 1 日，外交部与国家移民管理局正式宣布将 49 国（含 2026 年 2 月新增的英国、加拿大）单方面免签政策延长至 2028 年 12 月 31 日；文莱未设固定截止期限。',
      },
      {
        q: '30 天单方面免签需要买第三国联程机票吗？',
        a: '不需要。与 240 小时过境免签不同，30 天单方面免签支持往返直飞（如东京 → 上海 → 东京），且可通过中国任一对外开放海陆空口岸入境。',
      },
      {
        q: '30 天停留期限从哪一天开始算？',
        a: '依据国家移民管理局官方规定，30 天停留期自入境次日起算，至第 30 天北京时间 23:59 止。工作、留学、记者采访仍须行前办妥签证。',
      },
      {
        q: '双边互免签证（如新加坡、泰国、马来西亚、阿联酋）与单方面免签有何区别？',
        a: '双边互免基于两国长期协定，通常允许普通护照单次停留 30 天、且任意 180 天内累计不超过 90 天；具体条款以中国领事服务网（cs.mfa.gov.cn）为准。',
      },
    ],
  },
  ja: {
    seoTitle: '中国30日ビザ免除チェッカー（50か国・2028年まで延長）— Go2China',
    seoDesc:
      '中国50か国30日一方的ビザ免除（2028年12月31日まで延長）、二国間相互免除、海南30日免除の対象かをパスポート別に即時確認し、30日出国期限の.icsを出力。',
    eyebrow: '50か国30日ビザ免除チェッカー · MFA/NIA検証済',
    heading: '中国30日ビザ免除・相互免除・海南免除チェッカー',
    answerFirst:
      '中国の30日一方的ビザ免除は50か国（日本・英国・カナダ等49か国は2028年12月31日まで延長、ブルネイは期限未設定）が対象で、全開放口岸から往復航空券のみで入国可能です。別途、シンガポール・タイ等の二国間相互免除（180日内累計90日）や海南省81か国30日免除があります。',
    lastVerifiedLabel: 'ルール確認日',
    stepCountry: '1. パスポート発行国・地域',
    countryPlaceholder: '国籍を選択してください…',
    otherOption: 'その他の国籍（一覧外）',
    stepPassport: '2. パスポート種別',
    passportOrdinary: '一般旅券（通常の観光・商用パスポート）',
    passportDiplomatic: '外交・公用旅券',
    passportEmergency: '緊急・臨時渡航書 / BNO / ETD',
    stepPurpose: '3. 主な渡航目的',
    purposeAllowed: '観光、商用、親族訪問、交流訪問、トランジット',
    purposeRestricted: '就労、長期留学、取材報道、定住',
    stepEntryDate: '4. 入国予定日（任意・30日出国期限.ics作成用）',
    stepStayDays: '5. 滞在予定日数',
    daysUnit: '日',
    stepPrior180: '6. 過去180日以内の中国ビザ免除滞在日数（二国間協定確認用）',
    prior180Hint: 'シンガポール・タイ・マレーシア等の二国間協定（通常180日内累計90日上限）の確認に使用します。',
    checkBtn: '30日ビザ免除を判定',
    exportIcsBtn: '30日出国期限リマインダー出力（.ics）',
    icsHint: '滞在日数は入国翌日から起算し、30日目の北京時間（UTC+8）23:59まで有効です。',
    clockStartLabel: '1日目開始',
    exitDeadlineLabel: '最終出国期限（30日目）',
    validUntilLabel: '措置期限',
    validFromLabel: '適用開始日',
    openEndedLabel: '終了期限の定めなし',
    bilateralQuotaFmt: '180日内累計見込：{total} / 90日（帰国後残日数：{remaining}日）',
    also240hHint: '57か国対象・240時間（10日）トランジット免除も利用可能です。',
    alsoHainanHint: '海南省限定30日ビザ免除の対象国でもあります（海南省内のみ）。',
    open240hToolBtn: '240時間トランジット・65口岸チェッカーを開く',
    outcomes: {
      invalid_input: {
        badge: '入力確認',
        title: '国籍と滞在日数（1〜365日）を入力してください',
        body: 'パスポート発行国を選び、1〜365日の滞在予定日数を指定すると判定結果が表示されます。',
      },
      visa_or_consulate_required_passport: {
        badge: '大使館へ確認必須',
        title: '一般旅券以外の渡航書類は一方的ビザ免除の対象外です',
        body: '30日一方的ビザ免除は一般旅券のみ対象です。外交・公用旅券や緊急渡航書（ETD）・BNO等は中国大使館・領事館へご確認ください。',
      },
      visa_or_consulate_required_purpose: {
        badge: '事前ビザ取得が必要',
        title: '就労・留学・報道取材などは事前のビザ取得が必要です',
        body: 'ビザ免除は観光・商用・親族訪問・交流・トランジットに限られます。就労や長期留学には適切なビザが必要です。',
      },
      unilateral_30d_eligible: {
        badge: '30日一方的ビザ免除対象',
        title: '30日ビザ免除で入国可能です（2028-12-31まで延長済）',
        body: '一般旅券で全開放口岸から最大30日間ビザなしで入国できます（往復航空券可・第三国航空券不要）。到着前にNIA公式の無料入国カードを登録できます。',
      },
      unilateral_brunei_open_ended: {
        badge: '30日免除（期限未設定）',
        title: 'ブルネイ一般旅券：30日ビザ免除（終了期限未設定）',
        body: 'ブルネイ一般旅券は30日ビザ免除対象です。現在終了期限は設定されていませんが、渡航前にNIA公式発表をご確認ください。',
      },
      unilateral_over_30d_visa_required: {
        badge: '30日上限超過',
        title: '滞在が30日を超えるため事前のビザ申請が必要です',
        body: '50か国リスト対象ですが1回あたり30日上限を超えています。出発前に中国ビザ申請サービスセンターで申請してください。',
      },
      bilateral_mutual_check_180d: {
        badge: '二国間相互ビザ免除',
        title: '二国間相互ビザ免除協定の対象国です（条件を確認）',
        body: '通常1回30日・180日内累計90日が上限の二国間協定があります。出発前に中国領事服務網（cs.mfa.gov.cn）で最新条項を確認してください。',
      },
      bilateral_mutual_limit_exceeded: {
        badge: '協定上限超過',
        title: '一般的な30日／180日内90日上限を超えています',
        body: '二国間協定の上限を超える滞在は事前のビザ取得または大使館での個別確認が必要です。',
      },
      transit_240h_fallback: {
        badge: '240時間トランジットまたはビザ',
        title: '30日免除対象外 — 240時間（10日）トランジット免除を確認',
        body: '50か国30日免除には含まれませんが、A → 中国本土 → B（第三国・地域）の経路なら24省65口岸で240時間ビザ免除トランジットが利用可能です。往復旅行はビザが必要です。',
      },
      hainan_regional_only: {
        badge: '海南省限定30日免除',
        title: '海南省のみ30日ビザ免除対象（本土他省はビザ必要）',
        body: '2026年12月18日拡大の海南81か国免除により海南省内のみ30日滞在可能です。本土の他省へ移動する場合はビザが必要です。',
      },
      check_official_embassy: {
        badge: '公式窓口で確認',
        title: '検証済み免除リスト外 — cs.mfa.gov.cnで確認してください',
        body: '当ツールの検証済み免除リストにない国籍です。最寄りの中国大使館または中国領事服務網で最新規定をご確認ください。',
      },
    },
    disclaimerHeading: '参考情報のご案内（法的助言ではありません）',
    disclaimerBody:
      '中国外交部（MFA）および国家移民管理局（NIA）の公開通知を整理した旅行計画用情報です。最終的な入国許可は入国審査官の判断に委ねられます（NIA 24時間窓口：12367）。',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        '中国外交部通知：49か国30日ビザ免除を2028年末まで延長',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        '国家移民管理局（NIA）：49か国免除延長公告（2026-12-01）',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'NIA公式FAQ：50か国一方的ビザ免除（ブルネイ含む）',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'NIA英語ポータル：一方的ビザ免除案内',
      'https://cs.mfa.gov.cn/': '中国領事服務網（二国間相互免除公式一覧）',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA：57か国240時間トランジット免除規定',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'NIA英語ポータル：海南省30日ビザ免除政策',
    },
    policyTableHeading: '中国ビザ免除入国ルート比較表（2026–2028確認済）',
    policyTableHeaders: ['制度', '対象国', '最長滞在', '期限', '主な条件'],
    policyTableRows: [
      ['一方的ビザ免除（延長）', '49か国（日本・英国・カナダ等）', '30日／回', '2028-12-31', '一般旅券、全開放口岸、往復可'],
      ['一方的ビザ免除（ブルネイ）', '1か国（ブルネイ）', '30日／回', '終了日未設定', '一般旅券、出発前にNIA確認'],
      ['二国間相互免除協定', 'シンガポール、タイ、マレーシア、UAE等', '通常30日', '恒久協定', '通常180日内累計90日上限'],
      ['海南省地域免除', '専用81か国（合算108か国、2026-12-18発効）', '30日', '現行有効', '海南省内限定（本土他省不可）'],
      ['240時間トランジット免除', '57か国（2026-08-20リスト）', '10日（240h）', '現行有効', '24省65口岸＋A→中国→B航空券'],
    ],
    countriesTableHeading: '30日一方的ビザ免除対象50か国一覧',
    countriesTableHeaders: ['地域', '対象国（50か国）'],
    regionHeaders: {
      europe_35: '欧州（35か国）',
      asia_7: 'アジア・湾岸（7か国）',
      americas_6: '米州（6か国）',
      oceania_2: 'オセアニア（2か国）',
    },
    bruneiNote: 'ブルネイ：現在終了期限の定めはありません。',
    ukCaNote: '英国・カナダ：2026-02-17発効、2028-12-31まで延長済。',
    relatedHeading: '240時間トランジット（65口岸）の確認や詳細ガイドはこちら',
    relatedDesc: '第三国経由ルールや省別制限都市の確認、または入国ガイドをご覧いただけます。',
    relatedTransitBtn: '240時間トランジット判定ツールへ',
    relatedGuideBtn: '中国ビザ免除ガイドを読む',
    faqs: [
      {
        q: '日本のパスポートはいつまで30日ビザ免除で中国へ行けますか？',
        a: '2026年12月1日の中国外交部・NIA発表により、日本を含む49か国の30日一方的ビザ免除は2028年12月31日まで延長されています。',
      },
      {
        q: '30日ビザ免除で往復航空券だけでも入国できますか？',
        a: 'はい。240時間トランジットとは異なり、第三国行きの航空券は不要で、日本と中国本土の単純往復でも全開放口岸から入国できます。',
      },
      {
        q: '30日間はいつから起算されますか？',
        a: '入国日の翌日から起算し、30日目の北京時間23:59まで滞在可能です。就労・留学・取材には事前のビザが必要です。',
      },
      {
        q: '二国間相互ビザ免除協定との違いは何ですか？',
        a: 'シンガポール・タイ・マレーシア・UAE等は恒久的な二国間協定に基づき、通常1回30日・任意180日内累計90日以内で免除されます。',
      },
    ],
  },
  ko: {
    seoTitle: '중국 30일 무비자 자격 확인기 (50개국·2028년 연장) — Go2China',
    seoDesc:
      '한국 등 50개국 중국 30일 일방적 무비자(2028-12-31 연장), 양자 상호 무비자(180일 중 90일), 하이난 30일 무비자 해당 여부를 확인하고 출국 마감일 .ics를 저장하세요.',
    eyebrow: '50개국 30일 무비자 확인기 · 외교부/NIA 검증',
    heading: '중국 30일 무비자 · 상호 무비자 · 하이난 무비자 확인기',
    answerFirst:
      '중국의 30일 일방적 무비자는 총 50개국(한국·영국·캐나다 등 49개국은 2028년 12월 31일까지 연장, 브루나이는 기한 미설정)에 적용되며 모든 개방 출입국항에서 왕복 항공권만으로 입국할 수 있습니다. 싱가포르·태국·말레이시아·UAE 등은 별도 양자 무비자 협정(통상 30일/180일 내 90일)이 적용됩니다.',
    lastVerifiedLabel: '규정 검증일',
    stepCountry: '1. 여권 발급 국가 또는 지역',
    countryPlaceholder: '여권 국적을 선택하세요…',
    otherOption: '기타 국적 (검증 목록 외)',
    stepPassport: '2. 여권 종류',
    passportOrdinary: '일반 여권 (표준 관광·상용 여권)',
    passportDiplomatic: '외교관 / 관용 여권',
    passportEmergency: '긴급·임시 여행증명서 / BNO / ETD',
    stepPurpose: '3. 주요 입국 목적',
    purposeAllowed: '관광, 상용(비즈니스), 친지 방문, 교류 방문, 환승',
    purposeRestricted: '취업, 장기 유학, 언론 취재, 장기 체류',
    stepEntryDate: '4. 입국 예정일 (선택 · 30일 출국 마감일 .ics 생성용)',
    stepStayDays: '5. 예정 체류 기간 (일)',
    daysUnit: '일',
    stepPrior180: '6. 최근 180일간 무비자 중국 체류 일수 (양자 협정국 확인용)',
    prior180Hint: '싱가포르·태국·말레이시아 등 양자 무비자 협정국의 ‘180일 내 누적 90일’ 한도 확인에 사용됩니다.',
    checkBtn: '30일 무비자 자격 확인',
    exportIcsBtn: '30일 출국 마감 알림 저장 (.ics)',
    icsHint: '체류 기간은 입국 다음 날부터 기산하여 30일째 베이징 시간(UTC+8) 23:59까지입니다.',
    clockStartLabel: '1일차 시작',
    exitDeadlineLabel: '최종 출국 마감 (30일차)',
    validUntilLabel: '정책 유효기간',
    validFromLabel: '시행 시작일',
    openEndedLabel: '종료 기한 미설정',
    bilateralQuotaFmt: '180일 누적 예상: {total} / 90일 (여행 후 잔여: {remaining}일)',
    also240hHint: '57개국 240시간(10일) 65개 항구 환승 무비자 대상에도 포함됩니다.',
    alsoHainanHint: '하이난성 한정 30일 지역 무비자 대상국이기도 합니다(하이난성 내 전용).',
    open240hToolBtn: '240시간 환승 · 65개 항구 검증기 열기',
    outcomes: {
      invalid_input: {
        badge: '입력 확인',
        title: '국적과 유효한 체류 일수(1~365일)를 선택하세요',
        body: '여권 발급국을 고르고 1~365일 사이의 체류 일수를 입력하면 즉시 판정됩니다.',
      },
      visa_or_consulate_required_passport: {
        badge: '대사관 확인 필요',
        title: '일반 여권 외 여행 서류는 일방적 무비자 대상이 아닙니다',
        body: '30일 일방적 무비자는 일반 여권 소지자에게만 적용됩니다. 외교관·관용 여권, 긴급 여권(ETD), BNO 등은 중국 대사관·영사관에 별도 확인하세요.',
      },
      visa_or_consulate_required_purpose: {
        badge: '사전 비자 필수',
        title: '취업·유학·언론 취재는 출발 전 비자가 필요합니다',
        body: '무비자 입국은 관광·상용·친지 방문·교류·환승에만 허용됩니다. 취업·장기 유학·취재 활동은 사전에 적합한 비자를 발급받아야 합니다.',
      },
      unilateral_30d_eligible: {
        badge: '30일 일방적 무비자 대상',
        title: '30일 무비자 입국 가능 (2028-12-31까지 연장)',
        body: '일반 여권으로 모든 개방 공항·항만·육로에서 최대 30일간 무비자 입국할 수 있습니다(왕복 항공권 가능, 제3국 환승표 불필요). 도착 전 NIA 공식 무료 입국카드를 작성하세요.',
      },
      unilateral_brunei_open_ended: {
        badge: '30일 무비자 (기한 미설정)',
        title: '브루나이 일반 여권: 30일 무비자 (종료 기한 미설정)',
        body: '브루나이 일반 여권은 30일 무비자 대상이며 종료 기한이 별도로 설정되어 있지 않습니다. 출발 전 NIA 공식 공지를 재확인하세요.',
      },
      unilateral_over_30d_visa_required: {
        badge: '30일 한도 초과',
        title: '체류 기간이 30일을 초과하여 사전 비자가 필요합니다',
        body: '50개국 일방적 무비자 대상국이지만 1회 30일 한도를 초과합니다. 출발 전 중국 비자신청서비스센터에서 비자를 신청하세요.',
      },
      bilateral_mutual_check_180d: {
        badge: '양자 상호 무비자 협정',
        title: '양자 일반 여권 무비자 협정 대상국 (세부 조항 확인)',
        body: '중국과 영구 양자 무비자 협정을 맺고 있으며 통상 1회 30일, 임의 180일 내 누적 90일이 적용됩니다. 출발 전 cs.mfa.gov.cn에서 조항을 확인하세요.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: '협정 한도 초과',
        title: '통상 1회 30일 또는 180일 내 90일 한도를 초과했습니다',
        body: '양자 협정 상한을 초과하는 일정은 출발 전 중국 대사관 확인 및 비자 발급이 필요합니다.',
      },
      transit_240h_fallback: {
        badge: '240시간 환승 또는 비자',
        title: '30일 무비자 목록 외 — 240시간(10일) 환승 무비자 확인',
        body: '50개국 30일 일방적 무비자 대상은 아니지만 A → 중국 본토 → B(제3국/지역) 일정이라면 24개 성 65개 항구에서 240시간 환승 무비자를 이용할 수 있습니다. 단순 왕복은 비자가 필요합니다.',
      },
      hainan_regional_only: {
        badge: '하이난성 한정 30일 무비자',
        title: '하이난성 30일 지역 무비자 가능 (본토 타 지역은 비자 필요)',
        body: '2026년 12월 18일 확대된 하이난 81개국 정책에 따라 하이난성 내에서만 30일 무비자 체류가 가능합니다. 타 성 이동 시 비자가 필요합니다.',
      },
      check_official_embassy: {
        badge: '공식 영사망 확인 필요',
        title: '검증된 무비자 목록 외 — cs.mfa.gov.cn 및 대사관 확인',
        body: '본 도구의 50개국·양자·57개국 환승 검증 목록에 없는 국적입니다. 중국 영사서비스망 또는 관할 대사관에서 최신 규정을 확인하세요.',
      },
    },
    disclaimerHeading: '참고 안내 (법률·이민 자문 아님)',
    disclaimerBody:
      '중국 외교부(MFA)와 국가이민관리국(NIA) 공식 공지를 여행 계획용으로 정리한 정보이며 법률 자문이 아닙니다. 최종 입국 허가는 입국심사관의 권한입니다(NIA 24시간 핫라인: 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        '중국 외교부 공지: 49개국 30일 무비자 2028-12-31 연장',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        '중국 국가이민관리국(NIA): 49개국 무비자 연장 공고 (2026-12-01)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'NIA 공식 FAQ: 50개국 일방적 무비자 (브루나이 포함)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'NIA 영문 포털: 일방적 무비자 입국 안내',
      'https://cs.mfa.gov.cn/': '중국 영사서비스망 (양자 무비자 협정 목록)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA: 57개국 240시간 환승 무비자 정책',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'NIA 영문 포털: 하이난 30일 지역 무비자 정책',
    },
    policyTableHeading: '중국 주요 무비자 입국 경로 요약 (2026–2028 검증)',
    policyTableHeaders: ['제도', '적용 대상', '최대 체류', '유효 기한', '핵심 조건'],
    policyTableRows: [
      ['일방적 무비자 (연장)', '49개국 (한국·영국·캐나다 등)', '30일 / 회', '2028-12-31', '일반 여권, 전 개방 항구, 왕복 가능'],
      ['일방적 무비자 (브루나이)', '1개국 (브루나이)', '30일 / 회', '종료일 미설정', '일반 여권, 출발 전 NIA 재확인'],
      ['양자 상호 무비자', '싱가포르, 태국, 말레이시아, UAE 등', '통상 30일', '영구 협정', '통상 임의 180일 내 누적 90일'],
      ['하이난 지역 무비자', '전용 81개국 (통합 108개국, 2026-12-18 시행)', '30일', '시행 중', '하이난성 한정, 타 성 이동 불가'],
      ['240시간 환승 무비자', '57개국 (NIA 2026-08-20 목록)', '10일 (240h)', '시행 중', '24개 성 65개 항구 + A→중국→B 환승표'],
    ],
    countriesTableHeading: '중국 30일 일방적 무비자 전체 50개국 지역별 목록',
    countriesTableHeaders: ['지역', '적용 국가 (50개국)'],
    regionHeaders: {
      europe_35: '유럽 (35개국)',
      asia_7: '아시아 · 걸프 (7개국)',
      americas_6: '미주 (6개국)',
      oceania_2: '오세아니아 (2개국)',
    },
    bruneiNote: '브루나이: 공식 종료 기한이 별도로 설정되어 있지 않습니다.',
    ukCaNote: '영국·캐나다: 2026-02-17 시행, 2028-12-31까지 연장 적용.',
    relatedHeading: '240시간 환승(65개 항구) 검증이나 입국 가이드가 필요하신가요?',
    relatedDesc: 'A→중국→B 제3국 환승 경로와 6개 도시제한 성을 검증하거나 전체 입국 가이드를 확인하세요.',
    relatedTransitBtn: '240시간 환승 검증기 열기',
    relatedGuideBtn: '중국 무비자 입국 가이드 읽기',
    faqs: [
      {
        q: '한국 여권의 중국 30일 무비자는 언제까지 유효한가요?',
        a: '2026년 12월 1일 중국 외교부와 국가이민관리국 공식 발표에 따라 한국을 포함한 49개국 30일 일방적 무비자는 2028년 12월 31일까지 연장되었습니다.',
      },
      {
        q: '30일 무비자는 제3국행 항공권 없이 단순 왕복도 가능한가요?',
        a: '네. 240시간 환승 무비자와 달리 한국 ↔ 중국 단순 왕복 항공권으로 전국 모든 개방 공항·항구에서 입국할 수 있습니다.',
      },
      {
        q: '30일 체류 기한은 어떻게 계산되나요?',
        a: '입국 다음 날부터 1일차로 계산하여 30일째 베이징 시간 23:59까지 체류할 수 있습니다. 취업·유학·취재는 사전 비자가 필수입니다.',
      },
      {
        q: '양자 상호 무비자 협정과 일방적 무비자의 차이는 무엇인가요?',
        a: '싱가포르·태국·말레이시아·UAE 등은 영구 양자 협정으로 통상 1회 30일, 180일 내 누적 90일 제한이 적용됩니다.',
      },
    ],
  },
  fr: {
    seoTitle: 'Vérificateur exemption de visa Chine 30 jours (50 pays, 2028) — Go2China',
    seoDesc:
      'Vérifiez si votre passeport bénéficie de l’exemption unilatérale de 30 jours en Chine (50 pays, prolongée jusqu’au 31/12/2028), d’un accord bilatéral ou de l’accès Hainan 30 jours.',
    eyebrow: 'Exemption 30 jours (50 pays) · Vérifié MFA / NIA',
    heading: 'Vérificateur d’exemption de visa 30 jours en Chine (50 pays)',
    answerFirst:
      'L’exemption unilatérale chinoise de 30 jours couvre 50 pays (49 prolongés jusqu’au 31 décembre 2028, dont la France, le Royaume-Uni et le Canada, plus Brunei sans date de fin) via tous les ports ouverts, aller-retour inclus. Des accords bilatéraux (30 j / 90 j sur 180 j) et le régime régional de Hainan (81 pays) couvrent d’autres passeports.',
    lastVerifiedLabel: 'Règles vérifiées le',
    stepCountry: '1. Pays ou territoire d’émission du passeport',
    countryPlaceholder: 'Choisissez un pays…',
    otherOption: 'Autre passeport (hors liste vérifiée)',
    stepPassport: '2. Type de passeport',
    passportOrdinary: 'Passeport ordinaire (tourisme / affaires)',
    passportDiplomatic: 'Passeport diplomatique / de service / officiel',
    passportEmergency: 'Titre d’urgence / temporaire / BNO / ETD',
    stepPurpose: '3. Motif principal du séjour',
    purposeAllowed: 'Tourisme, affaires, visite familiale, échange ou transit',
    purposeRestricted: 'Travail, études longues, journalisme ou résidence',
    stepEntryDate: '4. Date d’entrée prévue (facultatif pour alerte .ics à J+30)',
    stepStayDays: '5. Durée prévue du séjour (jours)',
    daysUnit: 'jours',
    stepPrior180: '6. Jours sans visa déjà passés en Chine sur les 180 derniers jours (accords bilatéraux)',
    prior180Hint: 'Permet de vérifier le plafond cumulé courant de 90 jours sur 180 jours des accords bilatéraux.',
    checkBtn: 'Vérifier l’éligibilité 30 jours',
    exportIcsBtn: 'Exporter la date limite J+30 (.ics)',
    icsHint: 'Les 30 jours courent à partir du lendemain de l’entrée jusqu’à 23h59 heure de Pékin (UTC+8) le 30e jour.',
    clockStartLabel: 'Début du jour 1',
    exitDeadlineLabel: 'Sortie au plus tard (jour 30)',
    validUntilLabel: 'Valable jusqu’au',
    validFromLabel: 'En vigueur depuis',
    openEndedLabel: 'Aucune date de fin fixée',
    bilateralQuotaFmt: 'Cumul estimé sur 180 j : {total} / 90 jours (solde après voyage : {remaining} j)',
    also240hHint: 'Également éligible au transit sans visa de 240 heures (65 ports).',
    alsoHainanHint: 'Également éligible à l’exemption régionale 30 jours pour Hainan uniquement.',
    open240hToolBtn: 'Ouvrir le validateur transit 240 h & 65 ports',
    outcomes: {
      invalid_input: {
        badge: 'Vérifiez la saisie',
        title: 'Choisissez un pays et une durée valide (1 à 365 jours)',
        body: 'Sélectionnez le pays d’émission de votre passeport et indiquez une durée de séjour entre 1 et 365 jours.',
      },
      visa_or_consulate_required_passport: {
        badge: 'Vérification consulaire requise',
        title: 'Les passeports non ordinaires sont exclus de l’exemption unilatérale',
        body: 'L’exemption de 30 jours s’applique uniquement aux passeports ordinaires. Les titres diplomatiques, de service, d’urgence (ETD) ou BNO doivent être vérifiés auprès d’une ambassade chinoise.',
      },
      visa_or_consulate_required_purpose: {
        badge: 'Visa préalable requis',
        title: 'Travail, études longues et journalisme exigent un visa avant le départ',
        body: 'L’exemption ne couvre que tourisme, affaires, visite familiale, échanges et transit. Tout emploi, cursus ou reportage nécessite un visa approprié.',
      },
      unilateral_30d_eligible: {
        badge: 'Exempté 30 jours (unilatéral)',
        title: 'Éligible à l’exemption de 30 jours (prolongée jusqu’au 31/12/2028)',
        body: 'Votre passeport ordinaire permet d’entrer par tout port ouvert pour 30 jours maximum (billet aller-retour accepté, pas de billet vers un pays tiers requis). Remplissez gratuitement la carte d’arrivée officielle NIA.',
      },
      unilateral_brunei_open_ended: {
        badge: 'Exempté 30 jours (sans date de fin)',
        title: 'Brunei : exemption de 30 jours sans date de fin publiée',
        body: 'Les passeports ordinaires du Brunei bénéficient de 30 jours sans visa sans date limite annoncée. Vérifiez les avis NIA avant votre vol.',
      },
      unilateral_over_30d_visa_required: {
        badge: 'Dépasse 30 jours',
        title: 'Séjour supérieur à 30 jours — demandez un visa avant le départ',
        body: 'Votre pays figure dans la liste des 50 pays, mais la durée dépasse le plafond de 30 jours par entrée. Déposez une demande de visa avant de voyager.',
      },
      bilateral_mutual_check_180d: {
        badge: 'Accord bilatéral mutuel',
        title: 'Couvert par un accord bilatéral d’exemption (vérifiez le plafond)',
        body: 'La Chine dispose d’un traité bilatéral permanent avec ce pays (généralement 30 jours par séjour et 90 jours sur 180 jours). Vérifiez la clause exacte sur cs.mfa.gov.cn.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: 'Plafond bilatéral dépassé',
        title: 'Dépasse la limite courante de 30 j / séjour ou 90 j sur 180 j',
        body: 'Votre séjour dépasse le quota usuel des accords bilatéraux. Demandez un visa ou confirmez votre traité auprès de l’ambassade de Chine.',
      },
      transit_240h_fallback: {
        badge: 'Transit 240 h ou visa',
        title: 'Hors liste 30 jours — vérifiez le transit sans visa 240 heures',
        body: 'Ce passeport ne relève pas des 50 pays à 30 jours, mais est éligible au transit 240 h (10 jours) sur 65 ports en 24 provinces pour un trajet A → Chine continentale → B (pays/région tiers). Un aller-retour exige un visa.',
      },
      hainan_regional_only: {
        badge: 'Hainan 30 jours uniquement',
        title: 'Éligible à l’exemption régionale 30 jours pour Hainan (visa requis ailleurs)',
        body: 'Le régime élargi de Hainan (81 pays au 18/12/2026) autorise 30 jours dans la province de Hainan uniquement. Tout déplacement vers le reste de la Chine continentale requiert un visa.',
      },
      check_official_embassy: {
        badge: 'Vérifier sur cs.mfa.gov.cn',
        title: 'Hors listes vérifiées — confirmez auprès de l’ambassade',
        body: 'Cette nationalité ne figure pas dans nos ensembles vérifiés (50 pays unilatéraux, accords bilatéraux représentatifs ou transit 240 h). Consultez cs.mfa.gov.cn.',
      },
    },
    disclaimerHeading: 'Information de référence — pas un avis juridique',
    disclaimerBody:
      'Synthèse basée sur les avis officiels MFA et NIA pour planifier votre voyage. La décision finale d’admission revient exclusivement aux agents d’immigration chinois au port d’entrée (ligne NIA 24h/24 : 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        'Avis MFA : prolongation de l’exemption 30 j pour 49 pays jusqu’au 31/12/2028',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        'Annonce NIA : prolongation de l’exemption unilatérale (01/12/2026)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'FAQ NIA : règles d’exemption 50 pays (dont Brunei)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'Portail NIA (EN) : politique d’exemption unilatérale',
      'https://cs.mfa.gov.cn/': 'Réseau consulaire chinois (registre des traités bilatéraux)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA : transit sans visa 240 heures (57 pays)',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'Portail NIA : exemption régionale Hainan 30 jours',
    },
    policyTableHeading: 'Voies vérifiées d’entrée sans visa en Chine (2026–2028)',
    policyTableHeaders: ['Dispositif', 'Pays couverts', 'Durée max', 'Échéance', 'Condition clé'],
    policyTableRows: [
      ['Exemption unilatérale (prolongée)', '49 pays (dont France, Royaume-Uni, Canada)', '30 j / entrée', '2028-12-31', 'Passeport ordinaire, tous ports ouverts, A/R OK'],
      ['Exemption unilatérale (Brunei)', '1 pays (Brunei)', '30 j / entrée', 'Sans fin fixée', 'Passeport ordinaire, vérifier l’avis NIA'],
      ['Accords bilatéraux', 'Singapour, Thaïlande, Malaisie, ÉAU, etc.', 'Généralement 30 j', 'Traité permanent', 'Généralement 90 jours max sur 180 jours'],
      ['Régime régional Hainan', '81 pays dédiés (108 au total, 18/12/2026)', '30 jours', 'En vigueur', 'Province de Hainan uniquement'],
      ['Transit sans visa 240 h', '57 pays (liste NIA 20/08/2026)', '10 j (240 h)', 'En vigueur', '65 ports en 24 provinces + billet A → CN → B'],
    ],
    countriesTableHeading: 'Les 50 pays de l’exemption unilatérale de 30 jours',
    countriesTableHeaders: ['Région', 'Pays éligibles (50)'],
    regionHeaders: {
      europe_35: 'Europe (35 pays)',
      asia_7: 'Asie & Golfe (7 pays)',
      americas_6: 'Amériques (6 pays)',
      oceania_2: 'Océanie (2 pays)',
    },
    bruneiNote: 'Brunei : aucune date de fin fixée à ce jour.',
    ukCaNote: 'Royaume-Uni et Canada : en vigueur depuis le 17/02/2026 jusqu’au 31/12/2028.',
    relatedHeading: 'Besoin de valider un transit 240 h sur 65 ports ?',
    relatedDesc: 'Vérifiez les itinéraires A→CN→B et les 6 provinces à villes restreintes ou lisez notre guide.',
    relatedTransitBtn: 'Ouvrir le validateur transit 240 h',
    relatedGuideBtn: 'Lire le guide d’entrée sans visa',
    faqs: [
      {
        q: 'Jusqu’à quand l’exemption de 30 jours pour la France est-elle valable ?',
        a: 'Le 1er décembre 2026, le MFA et la NIA ont prolongé l’exemption unilatérale de 30 jours pour 49 pays (dont la France, le Royaume-Uni et le Canada) jusqu’au 31 décembre 2028.',
      },
      {
        q: 'Faut-il un billet vers un pays tiers pour l’exemption de 30 jours ?',
        a: 'Non. Contrairement au transit 240 h, un simple vol aller-retour suffit et tous les ports ouverts chinois sont accessibles.',
      },
      {
        q: 'Comment se comptent les 30 jours ?',
        a: 'Le décompte démarre le lendemain de l’entrée et s’achève à 23h59 heure de Pékin le 30e jour. Travail, études et journalisme exigent un visa préalable.',
      },
      {
        q: 'Quelle différence avec les accords bilatéraux mutuels ?',
        a: 'Les accords bilatéraux (Singapour, Thaïlande, Malaisie, ÉAU…) sont permanents et prévoient généralement 30 jours par séjour dans la limite de 90 jours sur 180 jours.',
      },
    ],
  },
  es: {
    seoTitle: 'Verificador de exención de visa China 30 días (50 países, 2028) — Go2China',
    seoDesc:
      'Comprueba si tu pasaporte entra en la exención unilateral de 30 días de China (50 países, prorrogada hasta dic. 2028), acuerdos bilaterales o exención de Hainan.',
    eyebrow: 'Exención 30 días (50 países) · Verificado MFA / NIA',
    heading: 'Verificador de exención de visa de 30 días en China (50 países)',
    answerFirst:
      'La exención unilateral de 30 días de China abarca 50 países (49 prorrogados hasta el 31 de diciembre de 2028, incluidos España, Reino Unido, Canadá y 5 países latinoamericanos, más Brunéi sin fecha fin) por todos los puertos abiertos con vuelo de ida y vuelta. Acuerdos bilaterales (30 d / 90 en 180 d) y Hainan (81 países) cubren otras nacionalidades.',
    lastVerifiedLabel: 'Reglas verificadas',
    stepCountry: '1. País o territorio emisor del pasaporte',
    countryPlaceholder: 'Selecciona un país…',
    otherOption: 'Otro pasaporte (no incluido en la lista)',
    stepPassport: '2. Tipo de pasaporte',
    passportOrdinary: 'Pasaporte ordinario (turismo / negocios)',
    passportDiplomatic: 'Pasaporte diplomático / de servicio / oficial',
    passportEmergency: 'Documento de emergencia / temporal / BNO / ETD',
    stepPurpose: '3. Motivo principal del viaje',
    purposeAllowed: 'Turismo, negocios, visita familiar, intercambio o tránsito',
    purposeRestricted: 'Trabajo, estudios largos, periodismo o residencia',
    stepEntryDate: '4. Fecha prevista de entrada (opcional para alerta .ics día 30)',
    stepStayDays: '5. Duración prevista de la estancia (días)',
    daysUnit: 'días',
    stepPrior180: '6. Días previos sin visa en China en los últimos 180 días (acuerdos bilaterales)',
    prior180Hint: 'Sirve para verificar el límite acumulado habitual de 90 días en 180 días de los tratados bilaterales.',
    checkBtn: 'Comprobar elegibilidad 30 días',
    exportIcsBtn: 'Exportar fecha límite día 30 (.ics)',
    icsHint: 'Los 30 días cuentan desde el día siguiente a la entrada hasta las 23:59 hora de Pekín (UTC+8) del día 30.',
    clockStartLabel: 'Inicio del día 1',
    exitDeadlineLabel: 'Salida máxima (día 30)',
    validUntilLabel: 'Vigente hasta',
    validFromLabel: 'En vigor desde',
    openEndedLabel: 'Sin fecha de fin publicada',
    bilateralQuotaFmt: 'Acumulado estimado en 180 d: {total} / 90 días (restan {remaining} días)',
    also240hHint: 'También elegible para tránsito sin visa de 240 horas (65 puertos).',
    alsoHainanHint: 'También elegible para la exención regional de 30 días en Hainan (solo Hainan).',
    open240hToolBtn: 'Abrir validador de tránsito 240 h y 65 puertos',
    outcomes: {
      invalid_input: {
        badge: 'Revisar datos',
        title: 'Elige un país y una estancia válida (1–365 días)',
        body: 'Selecciona el país emisor de tu pasaporte e indica entre 1 y 365 días de estancia.',
      },
      visa_or_consulate_required_passport: {
        badge: 'Consultar consulado',
        title: 'Los pasaportes no ordinarios quedan fuera de la exención unilateral',
        body: 'La exención de 30 días aplica solo a pasaportes ordinarios. Documentos diplomáticos, de servicio, temporales (ETD) o BNO requieren confirmación consular.',
      },
      visa_or_consulate_required_purpose: {
        badge: 'Visa previa obligatoria',
        title: 'Trabajo, estudios o periodismo requieren visado antes de viajar',
        body: 'La entrada sin visa cubre solo turismo, negocios, visita familiar, intercambios y tránsito.',
      },
      unilateral_30d_eligible: {
        badge: 'Sin visa 30 días (unilateral)',
        title: 'Elegible para entrada sin visa de 30 días (hasta 2028-12-31)',
        body: 'Con pasaporte ordinario puedes entrar por cualquier puerto abierto hasta 30 días (se permite vuelo ida y vuelta sin billete a un tercer país). Completa gratis la tarjeta de llegada oficial NIA.',
      },
      unilateral_brunei_open_ended: {
        badge: 'Sin visa 30 días (indefinido)',
        title: 'Brunéi: 30 días sin visa sin fecha límite publicada',
        body: 'Los titulares de pasaporte ordinario de Brunéi disponen de 30 días sin visa sin fecha final fijada. Confirma los avisos NIA antes de volar.',
      },
      unilateral_over_30d_visa_required: {
        badge: 'Supera 30 días',
        title: 'Tu estancia supera los 30 días — solicita visado antes de viajar',
        body: 'Tu país está en la lista de 50 países, pero la estancia supera el máximo de 30 días por entrada.',
      },
      bilateral_mutual_check_180d: {
        badge: 'Acuerdo bilateral mutuo',
        title: 'Cubierto por tratado bilateral de exención (verifica la cláusula)',
        body: 'China mantiene un acuerdo bilateral permanente con este país (normalmente 30 días por estancia y 90 días en cualquier periodo de 180 días). Confirma el detalle en cs.mfa.gov.cn.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: 'Límite bilateral superado',
        title: 'Supera el límite habitual de 30 días o 90 días en 180 días',
        body: 'Solicita visado previo o consulta tu tratado específico ante la embajada de China.',
      },
      transit_240h_fallback: {
        badge: 'Tránsito 240 h o visa',
        title: 'Fuera de la lista de 30 días — revisa el tránsito de 240 horas',
        body: 'Este pasaporte no está en la exención unilateral de 30 días, pero califica para tránsito sin visa de 240 h (10 días) por 65 puertos en 24 provincias volando A → China → B (tercer país/región). Para ida y vuelta necesitas visa.',
      },
      hainan_regional_only: {
        badge: 'Solo Hainan 30 días',
        title: 'Elegible solo para exención regional de 30 días en Hainan',
        body: 'Bajo la ampliación de Hainan (81 países desde el 18/12/2026), puedes permanecer 30 días solo en la provincia de Hainan; salir hacia otras provincias requiere visa.',
      },
      check_official_embassy: {
        badge: 'Confirmar en embajada',
        title: 'No figura en nuestras listas verificadas — consulta cs.mfa.gov.cn',
        body: 'Verifica los requisitos vigentes de visado o tratado bilateral directamente en la embajada de China o cs.mfa.gov.cn.',
      },
    },
    disclaimerHeading: 'Referencia informativa — no constituye asesoría legal',
    disclaimerBody:
      'Compilado a partir de avisos oficiales de MFA y NIA solo para planificación. La admisión final corresponde exclusivamente a los oficiales de inmigración chinos en el puerto de entrada (línea NIA 24 h: 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        'Aviso MFA: prórroga de exención 30 días (49 países hasta 2028-12-31)',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        'Anuncio NIA: prórroga de exención unilateral (2026-12-01)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'Preguntas frecuentes NIA: 50 países sin visa (incl. Brunéi)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'Portal NIA (EN): política unilateral sin visa',
      'https://cs.mfa.gov.cn/': 'Red Consular de China (tratados bilaterales MFA)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA: política de tránsito sin visa 240 horas (57 países)',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'Portal NIA: exención regional de 30 días en Hainan',
    },
    policyTableHeading: 'Vías verificadas de entrada sin visa a China (2026–2028)',
    policyTableHeaders: ['Vía', 'Cobertura', 'Estancia máx.', 'Vigencia', 'Condición clave'],
    policyTableRows: [
      ['Exención unilateral (prorrogada)', '49 países (España, Argentina, Brasil, Chile, Perú, Uruguay, UK, Canadá…)', '30 días / entrada', '2028-12-31', 'Pasaporte ordinario, todos los puertos, ida y vuelta OK'],
      ['Exención unilateral (Brunéi)', '1 país (Brunéi)', '30 días / entrada', 'Sin fecha fin', 'Pasaporte ordinario, confirmar aviso NIA'],
      ['Tratados bilaterales', 'Singapur, Tailandia, Malasia, EAU, Ecuador, etc.', 'Típicamente 30 d', 'Tratado permanente', 'Típicamente máx. 90 días en 180 días'],
      ['Exención regional Hainan', '81 países dedicados (108 combinados, 18/12/2026)', '30 días', 'Vigente', 'Solo provincia de Hainan'],
      ['Tránsito sin visa 240 h', '57 países (lista NIA 20/08/2026)', '10 días (240 h)', 'Vigente', '65 puertos en 24 provincias + billete A → CN → B'],
    ],
    countriesTableHeading: 'Los 50 países de la exención unilateral de 30 días',
    countriesTableHeaders: ['Región', 'Países elegibles (50)'],
    regionHeaders: {
      europe_35: 'Europa (35 países)',
      asia_7: 'Asia y Golfo (7 países)',
      americas_6: 'América (6 países)',
      oceania_2: 'Oceanía (2 países)',
    },
    bruneiNote: 'Brunéi: sin fecha de vencimiento publicada.',
    ukCaNote: 'Reino Unido y Canadá: vigente desde 2026-02-17 hasta 2028-12-31.',
    relatedHeading: '¿Necesitas validar una ruta de tránsito de 240 h por 65 puertos?',
    relatedDesc: 'Comprueba rutas A→CN→B y provincias con límite de ciudades o lee la guía de entrada.',
    relatedTransitBtn: 'Abrir validador de tránsito 240 h',
    relatedGuideBtn: 'Leer guía de tránsito sin visa',
    faqs: [
      {
        q: '¿Hasta cuándo rige la exención de 30 días para España y Latinoamérica?',
        a: 'El 1 de diciembre de 2026, MFA y NIA prorrogaron hasta el 31 de diciembre de 2028 la exención de 30 días para 49 países, incluidos España, Argentina, Brasil, Chile, Perú, Uruguay, Reino Unido y Canadá.',
      },
      {
        q: '¿Necesito vuelo a un tercer país para la exención de 30 días?',
        a: 'No. A diferencia del tránsito de 240 horas, puedes viajar con vuelo de ida y vuelta y entrar por cualquier puerto chino abierto.',
      },
      {
        q: '¿Cómo se cuentan los 30 días de estancia?',
        a: 'Cuentan desde el día siguiente a la llegada hasta las 23:59 hora de Pekín del día 30. Trabajo, estudios y periodismo siguen requiriendo visado.',
      },
      {
        q: '¿Qué diferencia hay con los acuerdos bilaterales?',
        a: 'Los tratados bilaterales (Singapur, Tailandia, Malasia, EAU, Ecuador…) son permanentes y suelen limitar la estancia a 30 días por entrada y 90 días acumulados en 180 días.',
      },
    ],
  },
  ru: {
    seoTitle: 'Проверка безвиза в Китай на 30 дней (50 стран, до 2028) — Go2China',
    seoDesc:
      'Проверьте право на 30-дневный односторонний безвиз в Китай (50 стран, продлён до 31.12.2028, включая РФ), двусторонние соглашения или безвиз Хайнаня + экспорт .ics.',
    eyebrow: 'Проверка 30-дневного безвиза (50 стран) · МИД / NIA',
    heading: 'Проверка безвизового въезда в Китай на 30 дней (50 стран)',
    answerFirst:
      'Односторонний 30-дневный безвиз Китая охватывает 50 стран (49 стран продлены до 31 декабря 2028 года, включая Россию, Великобританию и Канаду, плюс Бруней без даты окончания) через любые открытые КПП и с обратным билетом. Дополнительно действуют постоянные двусторонние соглашения (30 дн. / 90 из 180 дн.) и региональный безвиз Хайнаня (81 страна).',
    lastVerifiedLabel: 'Правила проверены',
    stepCountry: '1. Страна или территория выдачи паспорта',
    countryPlaceholder: 'Выберите страну паспорта…',
    otherOption: 'Другой паспорт (вне проверенного списка)',
    stepPassport: '2. Тип паспорта',
    passportOrdinary: 'Обычный загранпаспорт (туристический/деловой)',
    passportDiplomatic: 'Дипломатический / служебный паспорт',
    passportEmergency: 'Временный / экстренный проездной документ / BNO / ETD',
    stepPurpose: '3. Основная цель поездки',
    purposeAllowed: 'Туризм, бизнес, визит к родным, обмены или транзит',
    purposeRestricted: 'Работа, долгосрочная учёба, журналистика или ПМЖ',
    stepEntryDate: '4. Планируемая дата въезда (для напоминания .ics на 30-й день)',
    stepStayDays: '5. Планируемый срок пребывания (дней)',
    daysUnit: 'дн.',
    stepPrior180: '6. Дней без визы в Китае за последние 180 дней (для двусторонних соглашений)',
    prior180Hint: 'Используется для проверки типичного лимита 90 дней за 180 дней (Казахстан, Беларусь, ОАЭ, Таиланд и др.).',
    checkBtn: 'Проверить право на 30 дней',
    exportIcsBtn: 'Скачать напоминание о выезде на 30-й день (.ics)',
    icsHint: 'Отсчёт 30 дней начинается со следующего дня после въезда и заканчивается в 23:59 по Пекину (UTC+8) 30-го дня.',
    clockStartLabel: 'День 1 начинается',
    exitDeadlineLabel: 'Крайний выезд (30-й день)',
    validUntilLabel: 'Действует до',
    validFromLabel: 'Действует с',
    openEndedLabel: 'Дата окончания не установлена',
    bilateralQuotaFmt: 'Оценка за 180 дней: {total} / 90 дн. (остаток после поездки: {remaining} дн.)',
    also240hHint: 'Также доступен 240-часовой (10-дневный) транзит через 65 КПП.',
    alsoHainanHint: 'Также доступен региональный 30-дневный безвиз провинции Хайнань (только Хайнань).',
    open240hToolBtn: 'Открыть проверку транзита 240 ч и 65 КПП',
    outcomes: {
      invalid_input: {
        badge: 'Проверьте ввод',
        title: 'Выберите страну и корректный срок (1–365 дней)',
        body: 'Укажите страну выдачи паспорта и длительность поездки от 1 до 365 дней.',
      },
      visa_or_consulate_required_passport: {
        badge: 'Уточните в консульстве',
        title: 'Необычные паспорта не подпадают под односторонний безвиз',
        body: '30-дневный односторонний безвиз действует только для обычных загранпаспортов. Для дипломатических, служебных, временных документов (ETD) и BNO проверьте требования в посольстве КНР.',
      },
      visa_or_consulate_required_purpose: {
        badge: 'Требуется виза заранее',
        title: 'Работа, учёба и журналистика требуют предварительной визы',
        body: 'Безвиз распространяется только на туризм, бизнес, посещение семьи, обмены и транзит.',
      },
      unilateral_30d_eligible: {
        badge: 'Односторонний безвиз 30 дней',
        title: 'Право на безвизовый въезд до 30 дней (продлён до 2028-12-31)',
        body: 'Владельцы обычных паспортов могут въезжать через любой открытый воздушный, наземный или морской КПП на срок до 30 дней (разрешён перелёт туда-обратно без билета в третью страну). Заполните бесплатную электронную карту прибытия NIA.',
      },
      unilateral_brunei_open_ended: {
        badge: 'Безвиз 30 дней (бессрочно)',
        title: 'Бруней: 30 дней без визы без установленной даты окончания',
        body: 'Владельцы обычных паспортов Брунея имеют право на 30-дневный безвиз; дата окончания не установлена. Проверяйте уведомления NIA перед вылетом.',
      },
      unilateral_over_30d_visa_required: {
        badge: 'Превышен лимит 30 дней',
        title: 'Поездка дольше 30 дней — оформите визу заранее',
        body: 'Страна входит в список 50 стран, но выбранный срок превышает 30 дней за въезд. Подайте документы на визу до поездки.',
      },
      bilateral_mutual_check_180d: {
        badge: 'Двусторонний безвиз',
        title: 'Действует двустороннее соглашение о взаимном безвизе',
        body: 'Между Китаем и этой страной действует постоянное соглашение (обычно до 30 дней за поездку и 90 дней в любой 180-дневный период). Сверьте точные условия на cs.mfa.gov.cn.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: 'Превышен лимит соглашения',
        title: 'Превышен стандартный лимит 30 дн. или 90 дн. за 180 дн.',
        body: 'Оформите визу заранее или уточните условия вашего двустороннего соглашения в посольстве КНР.',
      },
      transit_240h_fallback: {
        badge: 'Транзит 240 ч или виза',
        title: 'Нет в списке 30 дней — проверьте транзит 240 часов (10 дней)',
        body: 'Этот паспорт не входит в 50 стран 30-дневного безвиза, но подходит для 240-часового транзита через 65 КПП в 24 провинциях по маршруту A → Китай → B (третья страна/регион). Для поездки туда-обратно нужна виза.',
      },
      hainan_regional_only: {
        badge: 'Только Хайнань 30 дней',
        title: 'Доступен региональный безвиз на Хайнань (30 дней); для материка нужна виза',
        body: 'По расширенному режиму Хайнаня (81 страна с 18.12.2026) разрешено пребывание до 30 дней только в провинции Хайнань.',
      },
      check_official_embassy: {
        badge: 'Проверить на cs.mfa.gov.cn',
        title: 'Вне проверенных списков — уточните в посольстве КНР',
        body: 'Эта страна не входит в проверенные списки 50-дневного одностороннего безвиза, основных двусторонних соглашений и 57 стран транзита 240 ч. Проверьте cs.mfa.gov.cn.',
      },
    },
    disclaimerHeading: 'Справочная информация — не юридическая консультация',
    disclaimerBody:
      'Собрано по официальным уведомлениям МИД КНР и NIA для планирования поездки. Окончательное решение о въезде всегда принимает пограничная служба КНР на пункте пропуска (горячая линия NIA 24/7: 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        'Уведомление МИД КНР: продление безвиза 30 дней для 49 стран до 31.12.2028',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        'Объявление NIA: продление одностороннего безвиза (01.12.2026)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'FAQ NIA: правила 50 стран (включая Бруней)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'Портал NIA (EN): политика одностороннего безвиза',
      'https://cs.mfa.gov.cn/': 'Консульская служба КНР (реестр двусторонних соглашений)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA: правила транзита 240 часов (57 стран)',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'Портал NIA: региональный безвиз Хайнаня 30 дней',
    },
    policyTableHeading: 'Проверенные режимы безвизового въезда в Китай (2026–2028)',
    policyTableHeaders: ['Режим', 'Охват', 'Макс. срок', 'Срок действия', 'Ключевое условие'],
    policyTableRows: [
      ['Односторонний безвиз (продлён)', '49 стран (включая РФ, Великобританию, Канаду)', '30 дн. / въезд', '2028-12-31', 'Обычный паспорт, любые открытые КПП, туда-обратно OK'],
      ['Односторонний безвиз (Бруней)', '1 страна (Бруней)', '30 дн. / въезд', 'Без даты конца', 'Обычный паспорт, сверять уведомления NIA'],
      ['Двусторонние соглашения', 'Казахстан, Беларусь, ОАЭ, Таиланд, Сербия и др.', 'Обычно 30 дн.', 'Постоянный договор', 'Обычно не более 90 дней за 180 дней'],
      ['Региональный безвиз Хайнаня', '81 страна (108 суммарно с 18.12.2026)', '30 дней', 'Действует', 'Только провинция Хайнань'],
      ['Транзит без визы 240 ч', '57 стран (список NIA от 20.08.2026)', '10 дн. (240 ч)', 'Действует', '65 КПП в 24 провинциях + билет A → CN → B'],
    ],
    countriesTableHeading: 'Все 50 стран одностороннего 30-дневного безвиза Китая',
    countriesTableHeaders: ['Регион', 'Страны с правом въезда (50)'],
    regionHeaders: {
      europe_35: 'Европа (35 стран)',
      asia_7: 'Азия и Залив (7 стран)',
      americas_6: 'Америка (6 стран)',
      oceania_2: 'Океания (2 страны)',
    },
    bruneiNote: 'Бруней: дата окончания не установлена.',
    ukCaNote: 'Великобритания и Канада: действуют с 17.02.2026 по 31.12.2028.',
    relatedHeading: 'Нужно проверить транзит 240 часов через 65 КПП?',
    relatedDesc: 'Проверьте маршрут A→CN→B и ограничения по городам в 6 провинциях или откройте гид.',
    relatedTransitBtn: 'Открыть проверку транзита 240 ч',
    relatedGuideBtn: 'Читать гид по безвизовому транзиту',
    faqs: [
      {
        q: 'До какой даты действует 30-дневный безвиз в Китай для граждан России?',
        a: '1 декабря 2026 года МИД КНР и NIA продлили односторонний 30-дневный безвизовый режим для 49 стран (включая Россию) до 31 декабря 2028 года.',
      },
      {
        q: 'Нужен ли билет в третью страну для 30-дневного одностороннего безвиза?',
        a: 'Нет. В отличие от 240-часового транзита, достаточно обычного билета туда-обратно, и въезжать можно через любой открытый КПП.',
      },
      {
        q: 'Как отсчитываются 30 дней пребывания?',
        a: 'Срок начинается со следующего календарного дня после въезда и заканчивается в 23:59 по пекинскому времени на 30-й день.',
      },
      {
        q: 'Чем двусторонний безвиз отличается от одностороннего?',
        a: 'Двусторонние договоры (например, с Казахстаном, Беларусью, ОАЭ, Таиландом) действуют бессрочно и обычно ограничивают пребывание 30 днями за въезд и 90 днями в любой 180-дневный период.',
      },
    ],
  },
  de: {
    seoTitle: 'China 30-Tage-Visafreiheit-Prüfer (50 Länder, bis 2028) — Go2China',
    seoDesc:
      'Prüfen Sie, ob Ihr Reisepass für Chinas 30-Tage-Visafreiheit (50 Länder, verlängert bis 31.12.2028), bilaterale Abkommen oder Hainan 30 Tage berechtigt ist.',
    eyebrow: '30-Tage-Visafreiheit (50 Länder) · MFA / NIA geprüft',
    heading: 'China 30-Tage-Visafreiheit-Prüfer (50 Länder)',
    answerFirst:
      'Chinas einseitige 30-Tage-Visafreiheit gilt für 50 Länder (49 verlängert bis 31. Dezember 2028, u. a. Deutschland, Österreich, Schweiz, UK und Kanada, sowie Brunei ohne Enddatum) über alle offenen Grenzübergänge inkl. Hin- und Rückflug. Separate bilaterale Verträge (30 T. / 90 in 180 T.) und Hainans 81-Länder-Regelung ergänzen den Zugang.',
    lastVerifiedLabel: 'Regeln geprüft am',
    stepCountry: '1. Ausstellungsland Ihres Reisepasses',
    countryPlaceholder: 'Passland wählen…',
    otherOption: 'Anderer Reisepass (nicht in der geprüften Liste)',
    stepPassport: '2. Passart',
    passportOrdinary: 'Regulärer Reisepass (Tourismus / Geschäft)',
    passportDiplomatic: 'Diplomaten- / Dienst- / offizieller Pass',
    passportEmergency: 'Notfall- / vorläufiger Reiseausweis / BNO / ETD',
    stepPurpose: '3. Hauptzweck der Einreise',
    purposeAllowed: 'Tourismus, Geschäft, Familienbesuch, Austausch oder Transit',
    purposeRestricted: 'Erwerbstätigkeit, Langzeitstudium, Journalismus oder Wohnsitz',
    stepEntryDate: '4. Geplantes Einreisedatum (optional für 30-Tage-Frist .ics)',
    stepStayDays: '5. Geplante Aufenthaltsdauer (Tage)',
    daysUnit: 'Tage',
    stepPrior180: '6. Bisherige visafreie Tage in China in den letzten 180 Tagen (bilaterale Verträge)',
    prior180Hint: 'Zur Prüfung der typischen 90-Tage-pro-180-Tage-Grenze bilateraler Abkommen.',
    checkBtn: '30-Tage-Berechtigung prüfen',
    exportIcsBtn: '30-Tage-Ausreisefrist exportieren (.ics)',
    icsHint: 'Die 30 Tage zählen ab dem Tag nach der Einreise bis 23:59 Uhr Pekinger Zeit (UTC+8) am 30. Tag.',
    clockStartLabel: 'Tag 1 beginnt am',
    exitDeadlineLabel: 'Späteste Ausreise (Tag 30)',
    validUntilLabel: 'Gültig bis',
    validFromLabel: 'Gültig ab',
    openEndedLabel: 'Kein festes Enddatum veröffentlicht',
    bilateralQuotaFmt: 'Geschätzte 180-Tage-Summe: {total} / 90 Tage (Rest nach Reise: {remaining} Tage)',
    also240hHint: 'Ebenfalls berechtigt für den 240-Stunden-Transit über 65 Häfen.',
    alsoHainanHint: 'Ebenfalls berechtigt für Hainans regionale 30-Tage-Visafreiheit (nur Hainan).',
    open240hToolBtn: '240h-Transit- & 65-Häfen-Prüfer öffnen',
    outcomes: {
      invalid_input: {
        badge: 'Eingabe prüfen',
        title: 'Bitte Land und gültige Aufenthaltsdauer (1–365 Tage) angeben',
        body: 'Wählen Sie Ihr Passland und geben Sie eine Aufenthaltsdauer zwischen 1 und 365 Tagen ein.',
      },
      visa_or_consulate_required_passport: {
        badge: 'Konsulat prüfen',
        title: 'Nicht-reguläre Reisedokumente sind von der einseitigen Visafreiheit ausgeschlossen',
        body: 'Die 30-Tage-Visafreiheit gilt ausschließlich für reguläre Reisepässe. Diplomaten-, Dienst-, vorläufige Pässe (ETD) oder BNO bitte direkt bei der chinesischen Botschaft klären.',
      },
      visa_or_consulate_required_purpose: {
        badge: 'Visum vorab erforderlich',
        title: 'Arbeit, Studium und Journalismus erfordern vorab ein Visum',
        body: 'Visafreie Einreise deckt nur Tourismus, Geschäft, Familienbesuche, Austausch und Transit ab.',
      },
      unilateral_30d_eligible: {
        badge: '30 Tage visafrei (einseitig)',
        title: 'Berechtigt für 30 Tage visafreie Einreise (verlängert bis 2028-12-31)',
        body: 'Mit regulärem Reisepass können Sie über jeden offenen Grenzübergang bis zu 30 Tage einreisen (Hin- und Rückflug erlaubt, kein Drittland-Ticket nötig). Nutzen Sie die kostenlose offizielle NIA-Einreisekarte.',
      },
      unilateral_brunei_open_ended: {
        badge: '30 Tage visafrei (offen)',
        title: 'Brunei: 30 Tage visafrei ohne festes Enddatum',
        body: 'Reguläre Pässe Bruneis sind ohne festgelegtes Ablaufdatum für 30 Tage visafrei berechtigt. Vor Abflug NIA-Hinweise prüfen.',
      },
      unilateral_over_30d_visa_required: {
        badge: 'Über 30 Tage',
        title: 'Aufenthalt überschreitet 30 Tage — Visum vorab beantragen',
        body: 'Ihr Pass steht auf der 50-Länder-Liste, aber der geplante Aufenthalt überschreitet das Limit von 30 Tagen pro Einreise.',
      },
      bilateral_mutual_check_180d: {
        badge: 'Bilaterales Abkommen',
        title: 'Durch bilaterales Visafreiheitsabkommen abgedeckt (Klausel prüfen)',
        body: 'Es besteht ein dauerhaftes bilaterales Abkommen (typisch 30 Tage pro Aufenthalt und 90 Tage in 180 Tagen). Details bitte auf cs.mfa.gov.cn prüfen.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: 'Vertragsgrenze überschritten',
        title: 'Überschreitet typische 30-Tage- oder 90-in-180-Tage-Grenze',
        body: 'Beantragen Sie ein Visum oder klären Sie die genaue Vertragsklausel mit der chinesischen Botschaft.',
      },
      transit_240h_fallback: {
        badge: '240h-Transit oder Visum',
        title: 'Nicht auf der 30-Tage-Liste — 240-Stunden-Transit (10 Tage) prüfen',
        body: 'Dieser Pass gehört nicht zu den 50 Ländern der 30-Tage-Regel, qualifiziert sich aber für den 240h-Transit über 65 Häfen in 24 Provinzen bei Flug A → China → B (Drittland/-region). Für Hin- und Rückflüge ist ein Visum nötig.',
      },
      hainan_regional_only: {
        badge: 'Nur Hainan 30 Tage',
        title: 'Nur für Hainans regionale 30-Tage-Visafreiheit berechtigt',
        body: 'Nach der Erweiterung auf 81 Länder (ab 18.12.2026) gilt die Visafreiheit nur innerhalb der Provinz Hainan; für andere Provinzen ist ein Visum nötig.',
      },
      check_official_embassy: {
        badge: 'Bei Botschaft prüfen',
        title: 'Nicht in geprüften Listen — bitte cs.mfa.gov.cn konsultieren',
        body: 'Diese Staatsangehörigkeit ist nicht in unseren geprüften Listen enthalten. Prüfen Sie cs.mfa.gov.cn oder Ihre zuständige chinesische Botschaft.',
      },
    },
    disclaimerHeading: 'Informationshinweis — keine Rechtsberatung',
    disclaimerBody:
      'Zusammengefasst aus offiziellen MFA- und NIA-Mitteilungen zur Reiseplanung. Die endgültige Einreiseentscheidung treffen ausschließlich chinesische Grenzbeamte am Einreisehafen (NIA-Hotline 24/7: 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        'MFA-Mitteilung: Verlängerung 30 Tage visafrei (49 Länder bis 31.12.2028)',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        'NIA-Ankündigung: Verlängerung der einseitigen Visafreiheit (01.12.2026)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'NIA-FAQ: 50-Länder-Regel (inkl. Brunei)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'NIA-Portal (EN): Einseitige Visafreiheit',
      'https://cs.mfa.gov.cn/': 'China Consular Service (bilaterale Verträge)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA: 240-Stunden-Transitpolitik (57 Länder)',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'NIA-Portal: Hainan 30-Tage-Regionalpolitik',
    },
    policyTableHeading: 'Geprüfte visafreie Einreisewege nach China (2026–2028)',
    policyTableHeaders: ['Regelung', 'Abdeckung', 'Max. Dauer', 'Gültigkeit', 'Kernbedingung'],
    policyTableRows: [
      ['Einseitige Visafreiheit (verlängert)', '49 Länder (DE, AT, CH, UK, CA u. a.)', '30 Tage / Einreise', '2028-12-31', 'Regulärer Pass, alle offenen Häfen, Hin- & Rückflug OK'],
      ['Einseitige Visafreiheit (Brunei)', '1 Land (Brunei)', '30 Tage / Einreise', 'Kein Enddatum', 'Regulärer Pass, vor Abflug NIA prüfen'],
      ['Bilaterale Abkommen', 'Singapur, Thailand, Malaysia, VAE u. a.', 'Typisch 30 Tage', 'Dauerhaft', 'Typisch max. 90 Tage in 180 Tagen'],
      ['Hainan-Regionalregelung', '81 Länder (108 gesamt, ab 18.12.2026)', '30 Tage', 'Aktiv', 'Nur Provinz Hainan'],
      ['240-Stunden-Transit', '57 Länder (NIA-Liste 20.08.2026)', '10 Tage (240h)', 'Aktiv', '65 Häfen in 24 Provinzen + Ticket A → CN → B'],
    ],
    countriesTableHeading: 'Alle 50 Länder der einseitigen 30-Tage-Visafreiheit',
    countriesTableHeaders: ['Region', 'Berechtigte Länder (50)'],
    regionHeaders: {
      europe_35: 'Europa (35 Länder)',
      asia_7: 'Asien & Golf (7 Länder)',
      americas_6: 'Amerika (6 Länder)',
      oceania_2: 'Ozeanien (2 Länder)',
    },
    bruneiNote: 'Brunei: derzeit kein festes Enddatum veröffentlicht.',
    ukCaNote: 'Vereinigtes Königreich & Kanada: ab 17.02.2026 bis 31.12.2028.',
    relatedHeading: '240-Stunden-Transit über 65 Häfen prüfen?',
    relatedDesc: 'Validieren Sie A→CN→B-Routen und 6 städtebegrenzte Provinzen oder lesen Sie den Einreise-Guide.',
    relatedTransitBtn: '240h-Transit-Prüfer öffnen',
    relatedGuideBtn: 'China-Transit-Guide lesen',
    faqs: [
      {
        q: 'Wie lange gilt die 30-Tage-Visafreiheit für Deutschland, Österreich und die Schweiz?',
        a: 'Am 1. Dezember 2026 verlängerten MFA und NIA die 30-Tage-Visafreiheit für 49 Länder (inkl. DE, AT, CH, UK und CA) bis zum 31. Dezember 2028.',
      },
      {
        q: 'Brauche ich ein Weiterflugticket in ein Drittland?',
        a: 'Nein. Anders als beim 240h-Transit genügt ein normaler Hin- und Rückflug über jeden offenen chinesischen Grenzübergang.',
      },
      {
        q: 'Wie werden die 30 Tage gezählt?',
        a: 'Die Frist beginnt am Tag nach der Einreise und endet am 30. Tag um 23:59 Uhr Pekinger Zeit. Arbeit, Studium und Journalismus erfordern ein Visum.',
      },
      {
        q: 'Was unterscheidet bilaterale Abkommen?',
        a: 'Bilaterale Abkommen (z. B. Singapur, Thailand, Malaysia, VAE) gelten dauerhaft und begrenzen Aufenthalte meist auf 30 Tage pro Einreise und 90 Tage innerhalb von 180 Tagen.',
      },
    ],
  },
  ar: {
    seoTitle: 'فحص الإعفاء من تأشيرة الصين لمدة 30 يوماً (50 دولة حتى 2028) — Go2China',
    seoDesc:
      'تحقق مما إذا كان جواز سفرك مؤهلاً للإعفاء الأحادي لمدة 30 يوماً (50 دولة، ممدّد حتى ديسمبر 2028، منها السعودية والكويت وعُمان والبحرين) أو الاتفاقيات الثنائية أو إعفاء هاينان.',
    eyebrow: 'فحص الإعفاء 30 يوماً (50 دولة) · موثّق من MFA وNIA',
    heading: 'فحص الأهلية للإعفاء من تأشيرة الصين لمدة 30 يوماً (50 دولة)',
    answerFirst:
      'تشمل سياسة الإعفاء الأحادي الصينية لمدة 30 يوماً 50 دولة (ممدّدة لـ 49 دولة حتى 31 ديسمبر 2028 وتشمل السعودية والكويت وعُمان والبحرين وبريطانيا وكندا، إضافة إلى بروناي دون تاريخ انتهاء) عبر جميع المنافذ المفتوحة مع قبول تذاكر الذهاب والعودة. كما تنطبق اتفاقيات ثنائية دائمة (الإمارات، قطر، سنغافورة وغيرها) وإعفاء هاينان الموسّع (81 دولة).',
    lastVerifiedLabel: 'تاريخ التحقق من القواعد',
    stepCountry: '1. بلد أو إقليم إصدار جواز السفر',
    countryPlaceholder: 'اختر بلد الجواز…',
    otherOption: 'جواز سفر آخر (غير مدرج في القائمة)',
    stepPassport: '2. نوع جواز السفر',
    passportOrdinary: 'جواز سفر عادي (سياحة / أعمال)',
    passportDiplomatic: 'جواز دبلوماسي / خاص / خدمة',
    passportEmergency: 'وثيقة سفر طارئة أو مؤقتة / BNO / ETD',
    stepPurpose: '3. الغرض الرئيسي من الدخول',
    purposeAllowed: 'السياحة أو الأعمال أو زيارة العائلة أو التبادل أو العبور',
    purposeRestricted: 'العمل أو الدراسة الطويلة أو الصحافة أو الإقامة',
    stepEntryDate: '4. تاريخ الدخول المتوقع (اختياري لتصدير تنبيه اليوم 30 بصيغة .ics)',
    stepStayDays: '5. مدة الإقامة المخططة (بالأيام)',
    daysUnit: 'يوماً',
    stepPrior180: '6. أيام الإقامة السابقة دون تأشيرة خلال آخر 180 يوماً (للاتفاقيات الثنائية)',
    prior180Hint: 'تُستخدم لحساب الحد التراكمي المعتاد (90 يوماً خلال 180 يوماً) لدول الاتفاقيات الثنائية مثل الإمارات وقطر وسنغافورة.',
    checkBtn: 'فحص أهلية الـ 30 يوماً',
    exportIcsBtn: 'تصدير موعد المغادرة لليوم 30 (.ics)',
    icsHint: 'يبدأ احتساب الـ 30 يوماً من اليوم التالي للدخول وينتهي الساعة 23:59 بتوقيت بكين (UTC+8) في اليوم الثلاثين.',
    clockStartLabel: 'بداية اليوم الأول',
    exitDeadlineLabel: 'آخر موعد للمغادرة (اليوم 30)',
    validUntilLabel: 'ساري حتى',
    validFromLabel: 'ساري اعتباراً من',
    openEndedLabel: 'لا يوجد تاريخ انتهاء محدد',
    bilateralQuotaFmt: 'الإجمالي التقديري خلال 180 يوماً: {total} / 90 يوماً (المتبقي بعد الرحلة: {remaining} يوماً)',
    also240hHint: 'مؤهل أيضاً للعبور دون تأشيرة لمدة 240 ساعة (10 أيام) عبر 65 منفذاً.',
    alsoHainanHint: 'مؤهل أيضاً للإعفاء الإقليمي لمقاطعة هاينان لمدة 30 يوماً (داخل هاينان فقط).',
    open240hToolBtn: 'فتح مدقق عبور 240 ساعة و65 منفذاً',
    outcomes: {
      invalid_input: {
        badge: 'تحقق من الإدخال',
        title: 'اختر بلد الجواز ومدة إقامة صالحة (1–365 يوماً)',
        body: 'اختر بلد إصدار جواز السفر وأدخل مدة الإقامة بين 1 و365 يوماً.',
      },
      visa_or_consulate_required_passport: {
        badge: 'مراجعة القنصلية مطلوبة',
        title: 'الوثائق غير العادية مستثناة من الإعفاء الأحادي',
        body: 'ينطبق الإعفاء الأحادي لمدة 30 يوماً على الجوازات العادية فقط. حاملي الجوازات الدبلوماسية أو الخاصة أو وثائق الطوارئ (ETD) يجب أن يراجعوا السفارة الصينية.',
      },
      visa_or_consulate_required_purpose: {
        badge: 'التأشيرة المسبقة إلزامية',
        title: 'العمل أو الدراسة أو الصحافة تتطلب تأشيرة قبل السفر',
        body: 'يشمل الإعفاء السياحة والأعمال وزيارة الأهل والتبادل والعبور فقط.',
      },
      unilateral_30d_eligible: {
        badge: 'إعفاء أحادي 30 يوماً',
        title: 'مؤهل للدخول دون تأشيرة لمدة 30 يوماً (ممدّد حتى 2028-12-31)',
        body: 'يمكن لحاملي الجواز العادي الدخول عبر أي منفذ مفتوح لمدة تصل إلى 30 يوماً مع قبول تذاكر الذهاب والعودة دون اشتراط تذكرة لبلد ثالث. أتمّ بطاقة الوصول الرسمية المجانية من NIA.',
      },
      unilateral_brunei_open_ended: {
        badge: 'إعفاء 30 يوماً (مفتوح المدة)',
        title: 'بروناي: إعفاء 30 يوماً دون تاريخ انتهاء محدد',
        body: 'حاملو الجواز العادي لبروناي مؤهلون لـ 30 يوماً دون تاريخ انتهاء معلن. راجع إعلانات NIA قبل السفر.',
      },
      unilateral_over_30d_visa_required: {
        badge: 'يتجاوز 30 يوماً',
        title: 'مدة الإقامة تتجاوز 30 يوماً — يلزم استخراج تأشيرة مسبقة',
        body: 'جوازك ضمن قائمة الـ 50 دولة لكن الإقامة تتجاوز الحد الأقصى البالغ 30 يوماً لكل دخول.',
      },
      bilateral_mutual_check_180d: {
        badge: 'اتفاقية إعفاء ثنائية متبادلة',
        title: 'مشمول باتفاقية إعفاء ثنائية دائمة (تحقق من الحد التراكمي)',
        body: 'تربط الصين بهذه الدولة اتفاقية إعفاء ثنائية دائمة للجوازات العادية (عادةً 30 يوماً لكل زيارة وبحد أقصى 90 يوماً خلال أي 180 يوماً). تأكد من بنود الاتفاقية على cs.mfa.gov.cn.',
      },
      bilateral_mutual_limit_exceeded: {
        badge: 'تجاوز حد الاتفاقية الثنائية',
        title: 'يتجاوز الحد المعتاد البالغ 30 يوماً أو 90 يوماً خلال 180 يوماً',
        body: 'يُرجى التقدم بطلب تأشيرة أو مراجعة السفارة الصينية للتحقق من شروط الاتفاقية الثنائية.',
      },
      transit_240h_fallback: {
        badge: 'عبور 240 ساعة أو تأشيرة',
        title: 'غير مدرج في قائمة الـ 30 يوماً — تحقق من عبور 240 ساعة (10 أيام)',
        body: 'هذا الجواز غير مشمول بالإعفاء الأحادي لـ 30 يوماً، لكنه مؤهل لعبور 240 ساعة عبر 65 منفذاً في 24 مقاطعة عند السفر بمسار A ← البر الصيني ← B (دولة/إقليم ثالث). رحلات الذهاب والعودة تتطلب تأشيرة.',
      },
      hainan_regional_only: {
        badge: 'إعفاء هاينان 30 يوماً فقط',
        title: 'مؤهل لإعفاء مقاطعة هاينان لمدة 30 يوماً (بقية الصين تتطلب تأشيرة)',
        body: 'وفق توسيع سياسة هاينان (81 دولة اعتباراً من 18 ديسمبر 2026)، يُسمح بالإقامة 30 يوماً داخل مقاطعة هاينان فقط.',
      },
      check_official_embassy: {
        badge: 'راجع السفارة / cs.mfa.gov.cn',
        title: 'غير مدرج في القوائم الموثّقة — تأكد من cs.mfa.gov.cn',
        body: 'هذه الجنسية غير مدرجة في قوائمنا الموثقة؛ يُرجى مراجعة شبكة الخدمات القنصلية الصينية أو أقرب سفارة.',
      },
    },
    disclaimerHeading: 'مرجع معلوماتي فقط — ليس استشارة قانونية',
    disclaimerBody:
      'ملخص مستند إلى الإعلانات الرسمية لوزارة الخارجية الصينية (MFA) وإدارة الهجرة الوطنية (NIA) لأغراض التخطيط فقط. قرار السماح بالدخول يعود حصراً لضباط الهجرة عند منفذ الدخول (خط NIA على مدار الساعة: 12367).',
    sourceLabels: {
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html':
        'إشعار وزارة الخارجية الصينية: تمديد الإعفاء 30 يوماً لـ 49 دولة حتى 2028-12-31',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html':
        'إعلان NIA: تمديد الإعفاء الأحادي لـ 49 دولة (2026-12-01)',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html':
        'الأسئلة الشائعة NIA: قواعد الـ 50 دولة (شاملة بروناي)',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html':
        'بوابة NIA الإنجليزية: سياسة الإعفاء الأحادي',
      'https://cs.mfa.gov.cn/': 'شبكة الخدمات القنصلية الصينية (سجل الاتفاقيات الثنائية)',
      'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html':
        'NIA: سياسة العبور دون تأشيرة لمدة 240 ساعة (57 دولة)',
      'https://en.nia.gov.cn/n147413/c166543/content.html':
        'بوابة NIA: الإعفاء الإقليمي لمقاطعة هاينان لمدة 30 يوماً',
    },
    policyTableHeading: 'مسارات الدخول دون تأشيرة الموثّقة إلى الصين (2026–2028)',
    policyTableHeaders: ['المسار', 'النطاق', 'أقصى إقامة', 'الصلاحية', 'الشرط الأساسي'],
    policyTableRows: [
      ['الإعفاء الأحادي (ممدّد)', '49 دولة (السعودية، الكويت، عُمان، البحرين، أوروبا، بريطانيا، كندا…)', '30 يوماً / دخول', '2028-12-31', 'جواز عادي، كل المنافذ المفتوحة، ذهاب وعودة مسموح'],
      ['الإعفاء الأحادي (بروناي)', 'دولة واحدة (بروناي)', '30 يوماً / دخول', 'دون تاريخ انتهاء', 'جواز عادي، راجع إعلان NIA قبل السفر'],
      ['الاتفاقيات الثنائية المتبادلة', 'الإمارات، قطر، سنغافورة، تايلاند، ماليزيا وغيرها', 'عادةً 30 يوماً', 'اتفاقية دائمة', 'عادةً حد أقصى 90 يوماً خلال أي 180 يوماً'],
      ['الإعفاء الإقليمي لهاينان', '81 دولة مخصصة (108 إجمالاً من 2026-12-18)', '30 يوماً', 'ساري المفعول', 'مقاطعة هاينان فقط'],
      ['عبور 240 ساعة دون تأشيرة', '57 دولة (قائمة NIA 2026-08-20)', '10 أيام (240 ساعة)', 'ساري المفعول', '65 منفذاً في 24 مقاطعة + تذكرة A ← الصين ← B'],
    ],
    countriesTableHeading: 'الدول الـ 50 المشمولة بالإعفاء الأحادي لمدة 30 يوماً',
    countriesTableHeaders: ['المنطقة', 'الدول المؤهلة (50 دولة)'],
    regionHeaders: {
      europe_35: 'أوروبا (35 دولة)',
      asia_7: 'آسيا والخليج (7 دول)',
      americas_6: 'الأمريكتان (6 دول)',
      oceania_2: 'أوقيانوسيا (دولتان)',
    },
    bruneiNote: 'بروناي: لا يوجد تاريخ انتهاء محدد حالياً.',
    ukCaNote: 'المملكة المتحدة وكندا: ساري من 2026-02-17 حتى 2028-12-31.',
    relatedHeading: 'هل تحتاج إلى فحص مسار عبور 240 ساعة عبر 65 منفذاً؟',
    relatedDesc: 'تحقق من مسارات A ← الصين ← B وحدود المدن في 6 مقاطعات أو اقرأ دليل العبور.',
    relatedTransitBtn: 'فتح مدقق عبور 240 ساعة',
    relatedGuideBtn: 'قراءة دليل العبور دون تأشيرة',
    faqs: [
      {
        q: 'هل تشمل سياسة الإعفاء لمدة 30 يوماً دول الخليج حتى 2028؟',
        a: 'نعم. تشمل القائمة الممددة حتى 31 ديسمبر 2028 كلاً من السعودية والكويت وعُمان والبحرين (إعفاء أحادي 30 يوماً)، فيما تتمتع الإمارات وقطر باتفاقيات إعفاء ثنائية دائمة.',
      },
      {
        q: 'هل أحتاج إلى تذكرة لبلد ثالث للاستفادة من الإعفاء لمدة 30 يوماً؟',
        a: 'لا. على عكس عبور 240 ساعة، يُسمح بالذهاب والعودة مباشرة عبر أي منفذ صيني مفتوح.',
      },
      {
        q: 'كيف تُحسب مدة الـ 30 يوماً؟',
        a: 'يبدأ العد من اليوم التالي للدخول وينتهي الساعة 23:59 بتوقيت بكين في اليوم الثلاثين. العمل والدراسة والصحافة تتطلب تأشيرة مسبقة.',
      },
      {
        q: 'ما الفرق بين الاتفاقيات الثنائية والإعفاء الأحادي؟',
        a: 'الاتفاقيات الثنائية (مثل الإمارات وقطر وسنغافورة) دائمة وتحد الإقامة عادةً بـ 30 يوماً للزيارة و90 يوماً تراكمياً خلال أي 180 يوماً.',
      },
    ],
  },
};
