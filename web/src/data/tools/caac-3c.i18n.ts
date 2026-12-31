// T03: 9-language i18n dictionary for China 3C Power Bank, Flight & HSR Security Checker.
// Strict Record<ToolLocale, Caac3cCopy>: S1 official CAAC/NRA facts separated cleanly from S3 community tips.
import type { ToolLocale } from '../guides-types';
import type { CaacPowerBankVerdict, ItemSecurityStatus } from '../../lib/caac-3c-checker';

export interface Caac3cVerdictCopy {
  badge: string;
  title: string;
  body: string;
}

export interface Caac3cCopy {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  lastVerifiedLabel: string;
  stepLegs: string;
  legDomestic: string;
  legIntlOnly: string;
  legHsr: string;
  step3c: string;
  markYes: string;
  markNo: string;
  markFaded: string;
  stepRecall: string;
  recallNo: string;
  recallYes: string;
  recallUnsure: string;
  stepMode: string;
  modeMah: string;
  modeWh: string;
  labelMah: string;
  labelVoltage: string;
  labelWh: string;
  labelUnits: string;
  stepExtraItems: string;
  labelLighter: string;
  labelAerosol: string;
  labelBlade: string;
  checkBtn: string;
  computedWhLabel: string;
  unlabeledLabel: string;
  legMatrixHeading: string;
  legDomesticShort: string;
  legIntlShort: string;
  legHsrShort: string;
  statusAllowed: string;
  statusApproval: string;
  statusBlocked: string;
  carryOnBanner: string;
  itemChecksHeading: string;
  itemLabels: { lighter: string; aerosol: string; blade: string };
  itemStatusLabels: Record<ItemSecurityStatus, string>;
  itemFlightCol: string;
  itemHsrCol: string;
  verdicts: Record<CaacPowerBankVerdict, Caac3cVerdictCopy>;
  communityTipBadge: string;
  communityTipHeading: string;
  communityTipBody: string;
  refTableHeading: string;
  refTableHeaders: [string, string, string, string, string];
  refFlightRuleLabels: { no_approval: string; airline_approval: string; prohibited: string };
  refHsrRuleLabels: { allowed_100wh: string; prohibited_over_100wh: string };
  compareTableHeading: string;
  compareTableHeaders: [string, string, string];
  compareTableRows: Array<[string, string, string]>;
  disclaimerHeading: string;
  disclaimerBody: string;
  sourceLabels: Record<string, string>;
  relatedHeading: string;
  relatedDesc: string;
  relatedTrainFlightBtn: string;
  relatedRail12306Btn: string;
  faqs: Array<{ q: string; a: string }>;
}

export const CAAC_3C_I18N: Record<ToolLocale, Caac3cCopy> = {
  en: {
    seoTitle: 'China 3C Power Bank & Flight Security Checker (CAAC) — Go2China',
    seoDesc:
      'Check if your power bank passes China’s mandatory 3C (CCC) domestic flight rule & 100Wh/160Wh limits, plus China high-speed rail vs flight security rules.',
    eyebrow: 'CAAC 2025-06-28 & NRA rail rules · S1 verified',
    heading: 'China 3C power bank, domestic flight & HSR security checker',
    answerFirst:
      'Since 28 June 2025, CAAC strictly prohibits power banks lacking a clear, intact China Compulsory Certification (3C / CCC) logo — or from recalled batches — on all mainland China domestic flights; CE, FCC, UL, and PSE marks do NOT substitute for 3C. Power banks are carry-on only (≤100Wh standard; 100–160Wh airline approval max 2; >160Wh banned; HSR single unit ≤100Wh) and must stay off in flight.',
    lastVerifiedLabel: 'Rules verified',
    stepLegs: '1. Which transport legs are in your China itinerary?',
    legDomestic: 'Includes a mainland China domestic flight (or domestic connecting leg)',
    legIntlOnly: 'Direct international flight into/out of China only',
    legHsr: 'China high-speed rail (G/D/C) or conventional train',
    step3c: '2. Does the power bank body show a clear oval CCC (3C) logo?',
    markYes: 'Yes — clear, legible 3C (CCC) certification mark',
    markNo: 'No — only CE / FCC / UL / PSE or no 3C mark',
    markFaded: 'Faded / scratched / unreadable 3C mark',
    stepRecall: '3. Is the model in a manufacturer recall batch?',
    recallNo: 'No — checked and not recalled',
    recallYes: 'Yes — recalled model or batch',
    recallUnsure: 'Unsure / have not checked recall list',
    stepMode: '4. Rated energy calculation (Wh = mAh × V ÷ 1000)',
    modeMah: 'Enter mAh & voltage (default 3.7V)',
    modeWh: 'Enter printed Wh directly',
    labelMah: 'Capacity (mAh)',
    labelVoltage: 'Cell voltage (V, usually 3.7V)',
    labelWh: 'Printed energy (Wh)',
    labelUnits: 'Number of power banks carried',
    stepExtraItems: '5. Optional: check accompanying security items (Flight vs HSR)',
    labelLighter: 'Carrying any lighter or matches',
    labelAerosol: 'Self-pressurized spray / cosmetic container labeled size (ml, 0 if none)',
    labelBlade: 'Pocket knife / scissors blade length (mm, 0 if none)',
    checkBtn: 'Check security compliance',
    computedWhLabel: 'Calculated rated energy',
    unlabeledLabel: 'Unlabeled / invalid',
    legMatrixHeading: 'Mode-by-mode power bank status',
    legDomesticShort: 'Mainland domestic flight',
    legIntlShort: 'Direct intl flight',
    legHsrShort: 'High-speed rail (12306)',
    statusAllowed: 'Allowed (carry-on only)',
    statusApproval: 'Airline approval (max 2)',
    statusBlocked: 'Blocked / high confiscation risk',
    carryOnBanner:
      'Mandatory aviation rule: NEVER place power banks in checked baggage, and keep them switched off throughout the entire flight.',
    itemChecksHeading: 'Accompanying items: Flight vs High-Speed Rail',
    itemLabels: {
      lighter: 'Lighters / matches',
      aerosol: 'Sprays / cosmetics (ml)',
      blade: 'Everyday knives / scissors (mm)',
    },
    itemStatusLabels: {
      allowed: 'Clear / none declared',
      restricted: 'Allowed within cap (see table)',
      blocked: 'Prohibited in cabin / carry-on',
    },
    itemFlightCol: 'Domestic flight (CAAC)',
    itemHsrCol: 'High-speed rail (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: 'Prohibited (unlabeled)',
        title: 'Unlabeled power banks are banned on both China flights and trains',
        body: 'Both CAAC aviation checkpoints and China Railway security prohibit lithium power banks without legible Wh or mAh/V markings.',
      },
      prohibited_over_160wh: {
        badge: 'Strictly prohibited (>160Wh)',
        title: 'Exceeds 160Wh maximum limit — prohibited on all flights and trains',
        body: 'Power banks above 160Wh are strictly banned in both carry-on and checked baggage on all civil flights, and also exceed China Railway’s 100Wh single-unit cap.',
      },
      prohibited_recalled_batch: {
        badge: 'Banned (recalled batch)',
        title: 'Recalled power bank models/batches are prohibited',
        body: 'CAAC’s 28 June 2025 directive strictly bans manufacturer-recalled power bank batches from flights. Do not bring a recalled lithium battery onto aircraft or trains.',
      },
      blocked_domestic_flight_3c: {
        badge: 'Blocked on domestic flights',
        title: 'Will be refused at mainland domestic airport security (mandatory 3C mark)',
        body: 'Under CAAC’s 28 June 2025 rule, every power bank on a mainland domestic flight must show a clear, intact 3C (CCC) logo and be non-recalled. Foreign CE, FCC, UL, or PSE logos are NOT accepted substitutes, and power banks cannot be placed in checked luggage.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: 'Exceeds 2-unit cap',
        title: 'Max 2 units allowed in the 100–160Wh tier (with airline approval)',
        body: 'Reduce to at most 2 power banks and obtain advance airline approval before flying; note that units >100Wh are not permitted on China high-speed rail.',
      },
      airline_approval_required_max_2: {
        badge: 'Airline approval needed · Blocked on HSR',
        title: '100–160Wh requires advance airline approval (max 2) and exceeds HSR 100Wh cap',
        body: 'Civil flights allow up to 2 carry-on units between 100Wh and 160Wh ONLY with prior airline approval (and a clear 3C mark on domestic flights). China Railway caps single power banks at ≤100Wh.',
      },
      caution_unit_count_over_2: {
        badge: 'Exceeds 2-unit cap',
        title: 'More than 2 power banks — check carrier quantity limit',
        body: 'Mainland aviation rules typically cap carry-on power banks at 2 pieces per passenger. Reduce to 1–2 compliant ≤100Wh units.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: 'Intl / HSR only · NO domestic flights',
        title: '≤100Wh OK for HSR / direct intl only — will be blocked on any mainland domestic leg',
        body: 'Because your unit lacks a verified clear 3C mark, do NOT board any China domestic flight with it (even a domestic connection on an international ticket). High-speed rail primarily enforces clear markings and ≤100Wh; security staff always have final discretion.',
      },
      pass_carryon_only: {
        badge: 'Compliant (carry-on only)',
        title: 'Meets CAAC 3C, Wh energy & China HSR carry-on limits',
        body: 'Carry in your cabin bag or pocket only (never checked luggage), ensure the 3C logo and Wh rating remain legible, and keep it switched off during flights.',
      },
    },
    communityTipBadge: 'Community experience (non-official fallback)',
    communityTipHeading: 'Practical workaround if your foreign power bank lacks 3C',
    communityTipBody:
      'Travelers flying China domestic legs report leaving non-3C Anker/Belkin units at home and either buying a compact 3C-certified power bank after landing in China or renting shared power banks (e.g., Meituan / Energy Monster via Alipay or WeChat) at malls, restaurants, and stations. Community observation only — checkpoint staff have final discretion.',
    refTableHeading: 'Common power bank mAh ↔ Wh conversion table (at 3.7V)',
    refTableHeaders: ['Capacity (mAh)', 'Voltage', 'Rated Wh', 'Flight rule (CAAC)', 'High-speed rail (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤100Wh: carry-on (3C required on domestic flights)',
      airline_approval: '100–160Wh: airline approval required (max 2)',
      prohibited: '>160Wh: strictly prohibited',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100Wh: allowed (clear label)',
      prohibited_over_100wh: '>100Wh: prohibited on rail',
    },
    compareTableHeading: 'China domestic flight (CAAC) vs high-speed rail (NRA) security rules',
    compareTableHeaders: ['Item / Rule', 'Domestic flight (CAAC)', 'High-speed rail (NRA / 12306)'],
    compareTableRows: [
      ['Power bank 3C (CCC) logo', 'Mandatory clear 3C mark since 2025-06-28; CE/FCC/UL/PSE NOT accepted; recalled batches banned', 'Clear energy label required; 3C not mandated for rail (≤100Wh cap)'],
      ['Power bank Wh & baggage', '≤100Wh carry-on; 100–160Wh max 2 with airline approval; >160Wh banned; NEVER checked; off in-flight', 'Single unit ≤100Wh; unlabeled banned; never exceed cap'],
      ['Lighters & matches', 'Strictly prohibited in BOTH carry-on and checked baggage', 'Up to 2 ordinary lighters allowed; smoking & vaping strictly banned onboard'],
      ['Sprays & cosmetics', 'General liquids checked; cosmetics ≤100 ml labeled container (1 per type)', 'Self-pressurized sprays ≤150 ml labeled container (1 per type, ≤600 ml total)'],
      ['Knives & multi-tools', 'Prohibited in cabin (check carrier rules for checked baggage)', 'Everyday blades >60 mm prohibited in carry-on; controlled knives banned'],
      ['Alcoholic beverages', 'Not allowed in cabin; sealed retail alcohol checked within airline ABV limits', 'Factory-sealed 24%–70% ABV capped at 3,000 ml; >70% ABV or unsealed banned'],
    ],
    disclaimerHeading: 'Official security disclaimer',
    disclaimerBody:
      'Compiled from CAAC and National Railway Administration (NRA) public regulations. Final screening decisions are always made by airport or railway security officers on site.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'CAAC Emergency Directive: 3C Power Bank Rule on Domestic Flights (2025-06-26)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        'Beijing Gov (EN): CAAC Mandatory 3C Rule Effective 2025-06-28',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        'Shanghai Gov (EN): Power Bank 3C & 100Wh / 160Wh Aviation Rules',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        'National Railway Administration: Prohibited & Restricted Rail Items Catalog',
    },
    relatedHeading: 'Comparing domestic flights vs China high-speed rail?',
    relatedDesc: 'Skip domestic 3C airport hassles where HSR wins door-to-door, or calculate 12306 ticket release dates.',
    relatedTrainFlightBtn: 'Open Train vs Flight estimator',
    relatedRail12306Btn: 'Open 12306 15-day release calendar',
    faqs: [
      {
        q: 'Do CE, FCC, UL, or PSE marks pass China’s domestic flight 3C power bank rule?',
        a: 'No. Since 28 June 2025, CAAC requires an intact, legible China Compulsory Certification (3C / CCC) logo and non-recalled batch status on mainland domestic flights.',
      },
      {
        q: 'Can I put a non-3C power bank into checked luggage instead?',
        a: 'No. Spare lithium batteries and power banks are strictly prohibited in checked luggage on all civil aviation flights worldwide and in China.',
      },
      {
        q: 'How do I convert mAh to Wh for my power bank?',
        a: 'Multiply mAh by nominal cell voltage (almost always 3.7V) and divide by 1,000. For example, 20,000 mAh × 3.7V ÷ 1,000 = 74Wh (within the 100Wh cap).',
      },
      {
        q: 'Are lighters allowed on Chinese domestic flights or high-speed trains?',
        a: 'Lighters and matches are strictly prohibited in both carry-on and checked baggage on Chinese flights. High-speed trains allow up to 2 ordinary lighters, though smoking and vaping are strictly forbidden onboard.',
      },
    ],
  },
  zh: {
    seoTitle: '中国民航 3C 充电宝安检与高铁随身物品自检器（CAAC）— Go2China',
    seoDesc:
      '输入 mAh/Wh 与行程段，一键自检 2025-06-28 中国民航国内航班强制 3C（CCC）充电宝禁令、100Wh/160Wh 阶梯、严禁托运，以及打火机/喷雾/刀具在飞机与高铁的差异。',
    eyebrow: '民航 CAAC 3C 禁令 & 国铁安检对照 · 官方核验',
    heading: '3C 充电宝与民航 / 高铁安检合规自检器',
    answerFirst:
      '自 2025 年 6 月 28 日起，中国民航局（CAAC）严禁旅客携带无清晰 3C（CCC）认证标识或属召回批次的充电宝乘坐中国境内航班；海外 CE、FCC、UL、PSE 标志均不可替代 3C，且充电宝严禁托运、机上全程禁用。能量上限：航班 ≤100Wh 免批、100–160Wh 须航司批准限 2 块、>160Wh 禁带；高铁单块限 ≤100Wh。',
    lastVerifiedLabel: '规则核验日期',
    stepLegs: '1. 本次中国行程包含哪些交通方式？',
    legDomestic: '含中国内地国内航班（含国际联程中的国内段）',
    legIntlOnly: '仅往返中国的国际直飞航班',
    legHsr: '乘坐中国高铁（G/D/C）或普速列车',
    step3c: '2. 充电宝机身是否有清晰完整的椭圆形 3C（CCC）标识？',
    markYes: '有——机身印有清晰可辨的 3C（CCC）标识',
    markNo: '无——仅有 CE / FCC / UL / PSE 或无 3C 标',
    markFaded: '3C 标识磨损模糊、辨认不清',
    stepRecall: '3. 该型号是否属于厂商召回批次？',
    recallNo: '否——已确认非召回批次',
    recallYes: '是——属于已公告召回批次',
    recallUnsure: '不确定 / 尚未核查召回清单',
    stepMode: '4. 额定能量换算（Wh = mAh × 电压 V ÷ 1000）',
    modeMah: '按容量 mAh 与电压换算（默认 3.7V）',
    modeWh: '直接输入机身标称 Wh 数值',
    labelMah: '标称容量（mAh）',
    labelVoltage: '电芯电压（V，常规 3.7V）',
    labelWh: '机身额定能量（Wh）',
    labelUnits: '随身携带块数',
    stepExtraItems: '5. 选填：顺带自检打火机 / 喷雾 / 刀具（飞机 vs 高铁）',
    labelLighter: '随身或行李中携带打火机 / 火柴',
    labelAerosol: '防晒喷雾 / 化妆品容器标称容积（ml，无则填 0）',
    labelBlade: '随身折叠刀 / 剪刀刃长（mm，无则填 0）',
    checkBtn: '立即自检安检合规性',
    computedWhLabel: '核算额定能量',
    unlabeledLabel: '无标称 / 数值无效',
    legMatrixHeading: '各交通方式充电宝放行结论',
    legDomesticShort: '内地国内航班',
    legIntlShort: '国际直飞航班',
    legHsrShort: '中国高铁（12306）',
    statusAllowed: '合规放行（仅限随身）',
    statusApproval: '须航司批准（限 2 块）',
    statusBlocked: '禁止携带 / 极高拦截风险',
    carryOnBanner: '民航硬红线：充电宝绝对严禁放入托运行李，且飞行全程须保持关闭禁止使用或充电。',
    itemChecksHeading: '伴随物品对比：国内航班 vs 高铁安检',
    itemLabels: {
      lighter: '打火机 / 火柴',
      aerosol: '喷雾 / 液态化妆品（ml）',
      blade: '日用刀具 / 剪刀（mm）',
    },
    itemStatusLabels: {
      allowed: '未申报 / 正常',
      restricted: '限额内合规（详见下表）',
      blocked: '禁止随身携带',
    },
    itemFlightCol: '国内航班（CAAC）',
    itemHsrCol: '高铁动车（国铁）',
    verdicts: {
      prohibited_unlabeled: {
        badge: '禁止携带（无标称）',
        title: '无清晰 Wh / mAh 参数标识的充电宝，飞机与高铁均禁止携带',
        body: '民航与铁路安检均严格禁止携带“三无”或参数模糊不清的锂电池充电宝。',
      },
      prohibited_over_160wh: {
        badge: '全面禁止（>160Wh）',
        title: '额定能量超过 160Wh——飞机与高铁一律严禁携带',
        body: '超过 160Wh 的充电宝在所有民航航班上均禁止随身携带及托运，且远超国铁单块 ≤100Wh 上限。',
      },
      prohibited_recalled_batch: {
        badge: '召回批次禁带',
        title: '厂商召回批次充电宝严禁登机与乘车',
        body: '民航局 2025-06-28 禁令明确禁止携带已公告召回批次充电宝乘机，存在热失控安全隐患。',
      },
      blocked_domestic_flight_3c: {
        badge: '国内航班将被拦截',
        title: '缺少清晰 3C 标识或未排除召回——中国国内航班安检将拒绝放行',
        body: '自 2025-06-28 起，乘坐中国内地国内航班（含国际联程国内段）必须具备清晰完整 3C（CCC）标志且非召回批次；海外 CE/FCC/UL/PSE 标识不可替代，亦不可办理托运。',
      },
      prohibited_over_2_units_100_160wh: {
        badge: '超过 2 块上限',
        title: '100–160Wh 区间最多限带 2 块（且须航司批准）',
        body: '请减至不超过 2 块并提前向航空公司申报批准；同时注意高铁严禁携带单块超 100Wh 充电宝。',
      },
      airline_approval_required_max_2: {
        badge: '须航司批准 · 高铁超标',
        title: '100–160Wh 需航司提前批准（限 2 块），且超出高铁 100Wh 上限',
        body: '民航允许经航司批准后随身携带至多 2 块 100–160Wh 充电宝（国内段仍须有清晰 3C 标）；但国铁规定单块充电宝不得超过 100Wh。',
      },
      caution_unit_count_over_2: {
        badge: '数量超限提醒',
        title: '携带超过 2 块充电宝——请核对承运航司数量上限',
        body: '民航常规限制每位旅客随身携带不超过 2 块合规充电宝，建议精简至 1–2 块。',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: '仅限国际直飞 / 高铁 · 禁飞国内段',
        title: '≤100Wh 高铁/国际直飞通常可行，但严禁用于任何内地国内航班',
        body: '该充电宝无清晰 3C 标，切勿携带搭乘任何中国内地国内航班（包括联程国内段）。高铁主要查验清晰标识与 ≤100Wh，最终放行以现场安检为准。',
      },
      pass_carryon_only: {
        badge: '合规放行（仅限随身）',
        title: '符合民航 3C 认证、能量限额与高铁随身标准',
        body: '请务必随身携带或置于登机包内（严禁托运），确保 3C 标志与参数清晰可见，飞行全程保持关闭。',
      },
    },
    communityTipBadge: '社区实测经验（非官方规则）',
    communityTipHeading: '海外充电宝没有 3C 标时的实用替代方案',
    communityTipBody:
      '社区旅客实测反馈：如有中国国内段航班，建议把无 3C 标的海外充电宝留在家中，落地中国后在正规门店/电商购买一块带 3C 标的轻便充电宝，或直接使用支付宝/微信随处扫码租借共享充电宝（商场、餐厅、车站随借随还）。以上仅为社区经验参考，安检现场拥有最终裁量权。',
    refTableHeading: '常见充电宝 mAh ↔ Wh 速查换算表（按 3.7V）',
    refTableHeaders: ['容量（mAh）', '电压', '额定能量 Wh', '民航规则（CAAC）', '高铁规则（国铁）'],
    refFlightRuleLabels: {
      no_approval: '≤100Wh：免批随身（国内段须清晰 3C 标）',
      airline_approval: '100–160Wh：须航司批准（限 2 块）',
      prohibited: '>160Wh：全面禁止携带与托运',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100Wh：标识清晰可随身携带',
      prohibited_over_100wh: '>100Wh：高铁禁止携带',
    },
    compareTableHeading: '中国国内航班（CAAC）vs 高铁动车（国铁）安检差异对照表',
    compareTableHeaders: ['物品 / 规则', '国内航班（CAAC）', '高铁动车（国家铁路局 / 12306）'],
    compareTableRows: [
      ['充电宝 3C（CCC）标识', '2025-06-28 起强制要求清晰 3C 标且非召回批次；CE/FCC/UL/PSE 无效', '要求标识清晰、单块 ≤100Wh；高铁暂不强制 3C 标'],
      ['充电宝 Wh 与托运', '≤100Wh 免批；100–160Wh 限 2 块须航司批准；>160Wh 禁带；严禁托运且机上禁用', '单块 ≤100Wh，无标识禁带'],
      ['打火机与火柴', '随身携带与托运行李一律全面禁止', '限带 2 个普通打火机；动车组全列严禁吸烟及电子烟'],
      ['喷雾与液态化妆品', '一般液态须托运；自用化妆品容器标称 ≤100ml（每种限 1 件）', '冷烫精/防晒/发胶等自喷压力容器单体 ≤150ml（每种限 1 件，累计 ≤600ml）'],
      ['日用刀具与剪刀', '严禁随身登机（合规刀具须按航司规定托运）', '单刃/日用刀具刃长 >60mm 禁随身携带；管制刀具全面禁止'],
      ['酒类饮品', '严禁随身登机；原厂封口酒类须按酒精浓度规定托运', '24%–70% 酒精度原厂封口且标志清晰累计 ≤3,000ml；>70% 或散装禁带'],
    ],
    disclaimerHeading: '安检法规信息声明',
    disclaimerBody:
      '本自检器依据中国民航局（CAAC）与国家铁路局公开目录整理，仅作行前规划参考。所有随身及托运物品均以机场与车站安检现场执行标准为准。',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        '中国民航局紧急通知：境内航班充电宝 3C 标识安检规定（2025-06-26）',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        '北京市政务网：2025-06-28 起国内航班强制 3C 充电宝规定',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        '上海市政务网：充电宝 3C 及 100Wh / 160Wh 携带规范',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        '国家铁路局：《铁路旅客禁止、限制携带和托运物品目录》权威解读',
    },
    relatedHeading: '在纠结选中国国内航班还是直接坐高铁？',
    relatedDesc: '在 35 条热门走廊对比高铁与飞机门到门总耗时，或反推 12306 提前 15 天放票日。',
    relatedTrainFlightBtn: '打开高铁 vs 飞机时间对比器',
    relatedRail12306Btn: '打开 12306 15 天放票与退改工具',
    faqs: [
      {
        q: '海外购买的 Anker 等充电宝有 CE/FCC/UL/PSE 标，能过中国国内航班安检吗？',
        a: '不能。自 2025 年 6 月 28 日起，中国民航局规定境内航班仅认可清晰完整的中国强制性产品认证 3C（CCC）标志，CE、FCC、UL、PSE 均不能替代。',
      },
      {
        q: '没有 3C 标的充电宝可以办理行李托运吗？',
        a: '绝对不行。民航安全规章严禁将任何充电宝或备用锂电池放入托运行李。',
      },
      {
        q: '机身只印了 mAh，怎么换算成 Wh？',
        a: '公式为 Wh = 容量(mAh) × 电芯电压(常规 3.7V) ÷ 1000。例如 20,000mAh × 3.7V ÷ 1000 = 74Wh（在 100Wh 以内）。',
      },
      {
        q: '打火机坐国内飞机和高铁有什么区别？',
        a: '国内航班随身和托运均全面禁止打火机与火柴；高铁允许携带不超过 2 个普通打火机，但全列严禁吸烟及吸电子烟。',
      },
    ],
  },
  ja: {
    seoTitle: '中国3Cモバイルバッテリー・国内線＆高速鉄道保安チェッカー — Go2China',
    seoDesc:
      '2025年6月28日施行の中国国内線3C（CCC）マーク義務と100Wh/160Wh上限をmAhから自動計算。ライター・スプレー・刃物の飛行機vs高速鉄道の違いも一括判定。',
    eyebrow: 'CAAC 3C規則 ＆ 国鉄保安規定 · 公式検証済',
    heading: '中国3Cモバイルバッテリー・航空＆高速鉄道保安チェッカー',
    answerFirst:
      '2025年6月28日以降、中国民用航空局（CAAC）は中国本土の国内線全便で鮮明な3C（CCC）マークのないモバイルバッテリーおよびリコール対象品の持ち込みを厳禁しています。PSE・CE・FCC・ULマークは代用不可で預け入れも禁止です（機内持込のみ・飛行中電源OFF・100Wh以下／100〜160Whは航空会社承認で2個まで／高速鉄道は1個100Wh以下）。',
    lastVerifiedLabel: 'ルール確認日',
    stepLegs: '1. 中国滞在中の利用交通機関を選択',
    legDomestic: '中国国内線フライトあり（国際線乗継の国内区間を含む）',
    legIntlOnly: '中国発着の国際直行便のみ',
    legHsr: '中国高速鉄道（G/D/C）または在来線',
    step3c: '2. 本体に鮮明な楕円形CCC（3C）マークがありますか？',
    markYes: 'あり — 鮮明に読める3C（CCC）マーク',
    markNo: 'なし — PSE / CE / FCC / ULのみ、または3C表示なし',
    markFaded: 'かすれて読めない3Cマーク',
    stepRecall: '3. メーカーのリコール対象ロットですか？',
    recallNo: 'いいえ — リコール対象外を確認済',
    recallYes: 'はい — リコール対象モデル／ロット',
    recallUnsure: '不明／未確認',
    stepMode: '4. 定格エネルギー換算（Wh = mAh × V ÷ 1000）',
    modeMah: 'mAhと電圧から計算（標準3.7V）',
    modeWh: '本体記載のWhを直接入力',
    labelMah: '容量（mAh）',
    labelVoltage: 'セル電圧（V、通常3.7V）',
    labelWh: '記載エネルギー（Wh）',
    labelUnits: '持ち込み個数',
    stepExtraItems: '5. 任意：同梱品チェック（国内線 vs 高速鉄道）',
    labelLighter: 'ライターまたはマッチを携帯',
    labelAerosol: 'スプレー・化粧品容器の表示容量（ml、なければ0）',
    labelBlade: 'ナイフ・ハサミの刃渡り（mm、なければ0）',
    checkBtn: '保安ルールを判定',
    computedWhLabel: '計算された定格エネルギー',
    unlabeledLabel: '表示なし／無効',
    legMatrixHeading: '交通機関別バッテリー判定',
    legDomesticShort: '中国国内線',
    legIntlShort: '国際直行便',
    legHsrShort: '高速鉄道（12306）',
    statusAllowed: '持込可（手荷物のみ）',
    statusApproval: '航空会社承認要（最大2個）',
    statusBlocked: '持込不可／没収リスク大',
    carryOnBanner: '航空絶対ルール：モバイルバッテリーの預け入れ荷物は厳禁、飛行中は常時電源OFFです。',
    itemChecksHeading: '同梱品比較：国内線 vs 高速鉄道',
    itemLabels: {
      lighter: 'ライター／マッチ',
      aerosol: 'スプレー／化粧品（ml）',
      blade: 'ナイフ／ハサミ（mm）',
    },
    itemStatusLabels: {
      allowed: '問題なし／携帯なし',
      restricted: '上限内で可（下表参照）',
      blocked: '機内・車内持込不可',
    },
    itemFlightCol: '国内線（CAAC）',
    itemHsrCol: '高速鉄道（NRA）',
    verdicts: {
      prohibited_unlabeled: {
        badge: '持込不可（表示なし）',
        title: '容量・Wh表示のないバッテリーは航空・鉄道ともに禁止です',
        body: '定格表示のないリチウム電池は空港および駅の保安検査で持ち込みできません。',
      },
      prohibited_over_160wh: {
        badge: '全面禁止（160Wh超）',
        title: '160Wh超のため全フライト・鉄道で持ち込み厳禁です',
        body: '160Whを超えるモバイルバッテリーは機内持込・預け入れともに禁止で、鉄道の100Wh上限も超えています。',
      },
      prohibited_recalled_batch: {
        badge: 'リコール対象品禁止',
        title: 'リコール対象ロットのバッテリーは持ち込めません',
        body: 'CAAC 2025年6月28日規定によりリコール対象品の搭乗持ち込みは厳禁です。',
      },
      blocked_domestic_flight_3c: {
        badge: '中国国内線で没収対象',
        title: '鮮明な3Cマーク不足のため中国国内線の保安検査を通過できません',
        body: '2025年6月28日以降、中国国内線では3C（CCC）マークが必須です。日本のPSEやCE/FCC/ULでは代用できず、預け入れも不可です。',
      },
      prohibited_over_2_units_100_160wh: {
        badge: '2個上限超過',
        title: '100〜160Wh区分は航空会社承認のうえ最大2個までです',
        body: '2個以内に減らし航空会社へ事前申請してください。なお100Wh超は高速鉄道に持ち込めません。',
      },
      airline_approval_required_max_2: {
        badge: '航空会社承認要 · 高速鉄道不可',
        title: '100〜160Whは航空会社事前承認（最大2個）が必要、高速鉄道は100Wh超で不可',
        body: '航空機は事前承認で2個まで機内持込可（国内線は3C必須）。中国高速鉄道は1個100Wh以下が上限です。',
      },
      caution_unit_count_over_2: {
        badge: '個数上限注意',
        title: '3個以上は航空会社の持込個数上限を超える可能性があります',
        body: '通常1人2個までが基準です。100Wh以下の適合品を1〜2個に絞ってください。',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: '国際線・高速鉄道のみ · 国内線不可',
        title: '100Wh以下の国際直行便・高速鉄道向き（中国国内線では没収されます）',
        body: '3Cマークがないため中国国内線への持ち込みは避けてください。高速鉄道は鮮明表示・100Wh以下が主基準ですが最終判断は現場保安員によります。',
      },
      pass_carryon_only: {
        badge: '適合（機内持込のみ）',
        title: 'CAAC 3C規則・Wh上限・高速鉄道基準に適合しています',
        body: '必ず手荷物として携行し（預け入れ厳禁）、飛行中は電源を切ってください。',
      },
    },
    communityTipBadge: 'コミュニティ実体験（非公式参考）',
    communityTipHeading: '3Cマークがない海外製バッテリーの実用的な対処法',
    communityTipBody:
      '中国国内線に乗る旅行者は、日本製の非3Cバッテリーを持参せず、現地到着後に3C認証品を購入するか、モールや駅・飲食店に普及しているシェア充電器（Alipay/WeChat対応）を活用しています。最終判断は保安検査員の裁量です。',
    refTableHeading: '主要容量 mAh ↔ Wh 換算表（3.7V基準）',
    refTableHeaders: ['容量（mAh）', '電圧', '定格 Wh', '航空規定（CAAC）', '高速鉄道（NRA）'],
    refFlightRuleLabels: {
      no_approval: '100Wh以下：承認不要で手荷物可（国内線は3C必須）',
      airline_approval: '100〜160Wh：航空会社承認要（最大2個）',
      prohibited: '160Wh超：全面禁止',
    },
    refHsrRuleLabels: {
      allowed_100wh: '100Wh以下：表示鮮明なら可',
      prohibited_over_100wh: '100Wh超：鉄道持込不可',
    },
    compareTableHeading: '中国国内線（CAAC）vs 高速鉄道（NRA）保安ルール比較',
    compareTableHeaders: ['品目・規則', '国内線（CAAC）', '高速鉄道（NRA / 12306）'],
    compareTableRows: [
      ['3C（CCC）マーク', '2025-06-28より鮮明な3C必須・PSE/CE/FCC/UL不可・リコール品禁止', '鮮明な容量表示必須・1個100Wh以下（3C義務なし）'],
      ['バッテリーWh・預け入れ', '100Wh以下可／100〜160Wh承認要2個迄／160Wh超不可／預け入れ厳禁／機内使用禁止', '1個100Wh以下、表示なし禁止'],
      ['ライター・マッチ', '機内持込・預け入れともに全面禁止', '普通ライター2個まで可（車内は電子タバコ含め全面禁煙）'],
      ['スプレー・化粧品', '一般液体は預け入れ；化粧品は容器表記100ml以下（種類別1点）', '自噴スプレー容器表記150ml以下（種類別1点・合計600ml以下）'],
      ['刃物・ハサミ', '機内持込不可（預け入れ規定確認）', '刃渡り60mm超は車内持込不可；規制刃物は全面禁止'],
      ['酒類', '機内持込不可（規定内の未開封品は預け入れ）', '未開封・表示明確な24〜70度は合計3,000ml以下；70度超・開封済は不可'],
    ],
    disclaimerHeading: '保安規定に関する免責事項',
    disclaimerBody:
      'CAACおよび国家鉄路局の公開規則に基づく参考情報です。最終的な持ち込み可否は各空港・駅の保安検査員の判断に従ってください。',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'CAAC緊急通知：国内線バッテリー3Cマーク義務化（2025-06-26）',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        '北京市政府（英語）：2025-06-28施行3C規則案内',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        '上海市政府（英語）：3C・100Wh/160Wh航空規則',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        '国家鉄路局：鉄道持込禁止・制限物品目録',
    },
    relatedHeading: '国内線と中国高速鉄道を比較中ですか？',
    relatedDesc: '35区間のドアツードア時間比較や12306の15日前発売カレンダーもご活用ください。',
    relatedTrainFlightBtn: '高速鉄道 vs 飛行機 比較ツールへ',
    relatedRail12306Btn: '12306 発売日・払戻計算ツールへ',
    faqs: [
      {
        q: '日本のPSEマーク付きモバイルバッテリーは中国国内線に持ち込めますか？',
        a: 'いいえ。2025年6月28日以降、中国国内線では鮮明な中国の3C（CCC）マークが必須で、PSE・CE・FCC・ULマークは代用できません。',
      },
      {
        q: '3Cのないバッテリーをスーツケースに入れて預けられますか？',
        a: '不可です。予備リチウム電池およびモバイルバッテリーの受託手荷物への預け入れは全フライトで厳禁です。',
      },
      {
        q: 'mAhからWhへの計算式は？',
        a: 'mAh × 公称電圧（通常3.7V）÷ 1000 です。例：20,000mAh × 3.7V ÷ 1000 = 74Wh（100Wh以下）。',
      },
      {
        q: 'ライターは中国国内線や高速鉄道に持ち込めますか？',
        a: '中国国内線では手荷物・預け入れともに全面禁止です。高速鉄道は普通ライター2個まで持ち込めますが車内禁煙です。',
      },
    ],
  },
  ko: {
    seoTitle: '중국 3C 보조배터리 · 국내선 & 고속철 보안검사 확인기 (CAAC) — Go2China',
    seoDesc:
      '2025-06-28 시행 중국 국내선 3C(CCC) 인증 의무 및 100Wh/160Wh 한도를 mAh로 자동 환산하고, 라이터·스프레이·칼의 항공 vs 고속철 규정을 비교 확인하세요.',
    eyebrow: 'CAAC 3C 규정 & 중국 철도 보안 · 공식 검증',
    heading: '중국 3C 보조배터리 · 국내선 & 고속철 보안 자가점검기',
    answerFirst:
      '2025년 6월 28일부터 중국민항국(CAAC)은 선명한 3C(CCC) 인증 마크가 없거나 리콜 대상인 보조배터리의 중국 국내선 반입을 전면 금지합니다. KC·CE·FCC·UL 마크는 3C를 대체할 수 없으며 위탁 수하물도 절대 불가합니다(기내 휴대 전용·비행 중 사용 금지·≤100Wh 기본 / 100~160Wh 항공사 승인 최대 2개 / 고속철 단품 ≤100Wh).',
    lastVerifiedLabel: '규정 검증일',
    stepLegs: '1. 중국 일정에 포함된 이동 수단을 선택하세요',
    legDomestic: '중국 국내선 항공편 포함 (국제선 환승 국내 구간 포함)',
    legIntlOnly: '중국 직항 국제선만 이용',
    legHsr: '중국 고속철도(G/D/C) 또는 일반 열차 이용',
    step3c: '2. 보조배터리 본체에 선명한 타원형 CCC(3C) 마크가 있나요?',
    markYes: '있음 — 선명하게 읽히는 3C(CCC) 마크',
    markNo: '없음 — KC / CE / FCC / UL만 있거나 3C 없음',
    markFaded: '3C 마크가 흐리거나 지워져 판독 불가',
    stepRecall: '3. 제조사 리콜 대상 모델/배치인가요?',
    recallNo: '아니오 — 리콜 대상 아님 확인',
    recallYes: '예 — 리콜 대상 모델/배치',
    recallUnsure: '모름 / 미확인',
    stepMode: '4. 정격 에너지 환산 (Wh = mAh × V ÷ 1000)',
    modeMah: 'mAh와 전압으로 계산 (기본 3.7V)',
    modeWh: '표기된 Wh 직접 입력',
    labelMah: '용량 (mAh)',
    labelVoltage: '셀 전압 (V, 보통 3.7V)',
    labelWh: '표기 에너지 (Wh)',
    labelUnits: '휴대 개수',
    stepExtraItems: '5. 선택: 동반 물품 보안 비교 (국내선 vs 고속철)',
    labelLighter: '라이터 또는 성냥 휴대',
    labelAerosol: '분사형 스프레이 / 화장품 용기 표기 용량 (ml, 없으면 0)',
    labelBlade: '접이식 칼 / 가위 날 길이 (mm, 없으면 0)',
    checkBtn: '보안 규정 점검',
    computedWhLabel: '계산된 정격 에너지',
    unlabeledLabel: '표기 없음 / 오류',
    legMatrixHeading: '이동 수단별 보조배터리 판정',
    legDomesticShort: '중국 국내선',
    legIntlShort: '국제 직항편',
    legHsrShort: '고속철도 (12306)',
    statusAllowed: '반입 가능 (기내 휴대 전용)',
    statusApproval: '항공사 승인 필요 (최대 2개)',
    statusBlocked: '반입 금지 / 압수 위험 높음',
    carryOnBanner: '항공 필수 규정: 보조배터리는 절대 위탁 수하물에 넣지 말고 비행 내내 전원을 끄세요.',
    itemChecksHeading: '동반 물품 비교: 국내선 vs 고속철도',
    itemLabels: {
      lighter: '라이터 / 성냥',
      aerosol: '스프레이 / 화장품 (ml)',
      blade: '일상용 칼 / 가위 (mm)',
    },
    itemStatusLabels: {
      allowed: '이상 없음 / 미휴대',
      restricted: '한도 내 허용 (아래 표 참조)',
      blocked: '기내/객실 반입 금지',
    },
    itemFlightCol: '국내선 (CAAC)',
    itemHsrCol: '고속철도 (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: '반입 금지 (표기 없음)',
        title: '용량/Wh 표기가 없는 보조배터리는 항공·철도 모두 금지됩니다',
        body: '선명한 정격 표기가 없는 리튬 배터리는 공항 및 기차역 보안검색을 통과할 수 없습니다.',
      },
      prohibited_over_160wh: {
        badge: '전면 금지 (>160Wh)',
        title: '160Wh 초과 — 모든 항공편 및 철도 반입 금지',
        body: '160Wh 초과 배터리는 기내·위탁 모두 엄격히 금지되며 고속철 100Wh 한도도 초과합니다.',
      },
      prohibited_recalled_batch: {
        badge: '리콜 대상 금지',
        title: '제조사 리콜 대상 배터리는 탑승 반입 금지입니다',
        body: 'CAAC 2025-06-28 지침에 따라 리콜 배치 보조배터리는 반입이 금지됩니다.',
      },
      blocked_domestic_flight_3c: {
        badge: '국내선 보안검색 차단',
        title: '중국 국내선 공항에서 반입 거부/압수 위험 (3C 마크 필수)',
        body: '2025-06-28부터 중국 국내선은 선명한 3C(CCC) 마크가 필수이며 KC·CE·FCC·UL 마크로 대체할 수 없고 위탁 수하물도 불가합니다.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: '2개 한도 초과',
        title: '100~160Wh 구간은 항공사 승인 하에 최대 2개까지 가능합니다',
        body: '2개 이하로 줄이고 항공사 사전 승인을 받으세요. 100Wh 초과는 중국 고속철 반입이 불가합니다.',
      },
      airline_approval_required_max_2: {
        badge: '항공사 승인 필요 · 고속철 초과',
        title: '100~160Wh는 항공사 사전 승인(최대 2개) 필요, 고속철은 100Wh 초과 불가',
        body: '항공편은 사전 승인 후 최대 2개 휴대 가능(국내선은 3C 필수)하지만 중국 고속철도는 단품 100Wh 이하만 허용합니다.',
      },
      caution_unit_count_over_2: {
        badge: '개수 초과 주의',
        title: '보조배터리 3개 이상 — 항공사 수량 제한 확인 필요',
        body: '중국 국내선 기준 통상 1인 최대 2개 이하로 제한되므로 1~2개로 줄이는 것이 안전합니다.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: '국제선·고속철 전용 · 국내선 불가',
        title: '≤100Wh 국제 직항·고속철 기준 적합 (중국 국내선 환승 시 압수 주의)',
        body: '3C 마크가 없으므로 중국 국내선 구간에는 절대 휴대하지 마세요. 고속철도는 선명한 표기와 ≤100Wh를 주로 확인하며 최종 판단은 현장 보안요원에게 있습니다.',
      },
      pass_carryon_only: {
        badge: '규정 적합 (기내 휴대 전용)',
        title: 'CAAC 3C 인증, Wh 한도 및 고속철 규정을 충족합니다',
        body: '반드시 기내 수하물로 휴대하고(위탁 금지), 3C 마크와 표기를 유지하며 비행 중 전원을 끄세요.',
      },
    },
    communityTipBadge: '커뮤니티 실경험 (비공식 참고)',
    communityTipHeading: '해외 구매 비-3C 보조배터리 대처 팁',
    communityTipBody:
      '중국 국내선을 타는 여행객들은 비-3C 보조배터리를 한국에 두고 와 현지에서 3C 인증 제품을 구매하거나, 쇼핑몰·식당·역마다 있는 공유 보조배터리(알리페이/위챗 대여)를 활용하는 경우가 많습니다. 최종 판단은 현장 보안검색대 기준을 따릅니다.',
    refTableHeading: '주요 보조배터리 mAh ↔ Wh 환산표 (3.7V 기준)',
    refTableHeaders: ['용량 (mAh)', '전압', '정격 Wh', '항공 규정 (CAAC)', '고속철도 (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤100Wh: 기내 휴대 (국내선 3C 필수)',
      airline_approval: '100~160Wh: 항공사 사전 승인 (최대 2개)',
      prohibited: '>160Wh: 전면 금지',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100Wh: 선명 표기 시 허용',
      prohibited_over_100wh: '>100Wh: 철도 반입 금지',
    },
    compareTableHeading: '중국 국내선(CAAC) vs 고속철도(NRA) 보안 규정 비교',
    compareTableHeaders: ['품목 / 규정', '국내선 (CAAC)', '고속철도 (NRA / 12306)'],
    compareTableRows: [
      ['3C(CCC) 마크', '2025-06-28부터 선명한 3C 필수 · KC/CE/FCC/UL 불가 · 리콜품 금지', '선명한 정격 표기 및 단품 ≤100Wh (3C 비의무)'],
      ['보조배터리 Wh·위탁', '≤100Wh 휴대 / 100~160Wh 승인 2개 / >160Wh 금지 / 위탁·기내사용 엄금', '단품 ≤100Wh, 무표기 금지'],
      ['라이터 · 성냥', '기내 휴대 및 위탁 수하물 모두 전면 금지', '일반 라이터 최대 2개 허용 (전 객실 금연·전자담배 금지)'],
      ['스프레이 · 화장품', '일반 액체 위탁; 화장품 용기 표기 ≤100ml (종류별 1개)', '자체 분사 용기 표기 ≤150ml (종류별 1개, 총 ≤600ml)'],
      ['칼 · 가위', '기내 반입 금지 (위탁 규정 확인)', '날 길이 >60mm 휴대 금지; 규제 도검류 전면 금지'],
      ['주류', '기내 반입 금지 (규정 도수 내 밀봉품 위탁)', '도수 24~70% 정품 밀봉·표기 명확 시 총 ≤3,000ml; >70%·개봉품 금지'],
    ],
    disclaimerHeading: '보안 규정 안내',
    disclaimerBody:
      '중국 민항국(CAAC)과 국가철로국(NRA) 공개 규정을 정리한 참고용 도구입니다. 최종 통과 여부는 현장 공항·역 보안검색 요원의 판단에 따릅니다.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'CAAC 긴급 통지: 국내선 보조배터리 3C 마크 의무화 (2025-06-26)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        '베이징시 정부(영문): 2025-06-28 시행 3C 규정 안내',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        '상하이시 정부(영문): 보조배터리 3C 및 100Wh/160Wh 규정',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        '중국 국가철로국: 철도 반입 금지·제한 물품 목록',
    },
    relatedHeading: '중국 국내선과 고속철도를 비교하고 계신가요?',
    relatedDesc: '35개 구간 도어투도어 소요시간 비교기와 12306 15일 예매 달력을 확인해 보세요.',
    relatedTrainFlightBtn: '고속철 vs 항공 비교기 열기',
    relatedRail12306Btn: '12306 예매·환불 계산기 열기',
    faqs: [
      {
        q: '한국 KC 인증이나 CE/FCC 마크가 있는 보조배터리로 중국 국내선을 탈 수 있나요?',
        a: '불가능합니다. 2025년 6월 28일부터 중국 국내선에서는 선명한 중국 3C(CCC) 마크가 필수이며 KC·CE·FCC·UL 마크는 인정되지 않습니다.',
      },
      {
        q: '3C 마크가 없으면 위탁 수하물로 부쳐도 되나요?',
        a: '절대 안 됩니다. 모든 항공편에서 보조배터리와 리튬 배터리의 위탁 수하물 반입은 엄격히 금지됩니다.',
      },
      {
        q: 'mAh를 Wh로 어떻게 계산하나요?',
        a: 'mAh × 셀 전압(보통 3.7V) ÷ 1,000 입니다. 예: 20,000mAh × 3.7V ÷ 1,000 = 74Wh.',
      },
      {
        q: '라이터는 중국 국내선과 고속철도 규정이 다른가요?',
        a: '네. 중국 항공편은 기내·위탁 모두 라이터를 전면 금지하지만, 고속철도는 일반 라이터 2개까지 휴대 가능합니다(열차 내 전면 금연).',
      },
    ],
  },
  fr: {
    seoTitle: 'Vérificateur batterie externe 3C CAAC & sécurité train Chine — Go2China',
    seoDesc:
      'Vérifiez la conformité 3C (CCC) obligatoire sur les vols intérieurs chinois (CAAC 28/06/2025), les limites 100 Wh / 160 Wh et les règles sécurité TGV vs avion.',
    eyebrow: 'Règles CAAC 3C & rail NRA · Vérifiées',
    heading: 'Vérificateur batterie externe 3C, vol intérieur et TGV en Chine',
    answerFirst:
      'Depuis le 28 juin 2025, la CAAC interdit sur tous les vols intérieurs en Chine continentale toute batterie externe sans logo 3C (CCC) lisible ou faisant l’objet d’un rappel ; les logos CE, FCC, UL ou PSE ne remplacent pas le 3C. Cabine uniquement (≤ 100 Wh standard ; 100–160 Wh accord compagnie max 2 ; > 160 Wh interdit ; TGV ≤ 100 Wh par unité) et éteinte en vol.',
    lastVerifiedLabel: 'Règles vérifiées le',
    stepLegs: '1. Quels trajets comporte votre itinéraire en Chine ?',
    legDomestic: 'Vol intérieur en Chine continentale (y compris correspondance intérieure)',
    legIntlOnly: 'Vol international direct vers/depuis la Chine uniquement',
    legHsr: 'Train à grande vitesse (G/D/C) ou train classique en Chine',
    step3c: '2. Votre batterie porte-t-elle un logo ovale CCC (3C) net ?',
    markYes: 'Oui — logo 3C (CCC) net et lisible',
    markNo: 'Non — uniquement CE / FCC / UL / PSE ou aucun logo 3C',
    markFaded: 'Logo 3C effacé ou illisible',
    stepRecall: '3. Le modèle appartient-il à un lot rappelé ?',
    recallNo: 'Non — vérifié hors rappel',
    recallYes: 'Oui — modèle ou lot rappelé',
    recallUnsure: 'Incertain / non vérifié',
    stepMode: '4. Calcul d’énergie (Wh = mAh × V ÷ 1000)',
    modeMah: 'Saisir mAh et tension (3,7 V par défaut)',
    modeWh: 'Saisir directement les Wh imprimés',
    labelMah: 'Capacité (mAh)',
    labelVoltage: 'Tension cellule (V, en général 3,7 V)',
    labelWh: 'Énergie imprimée (Wh)',
    labelUnits: 'Nombre de batteries transportées',
    stepExtraItems: '5. Optionnel : articles soumis à contrôle (Avion vs TGV)',
    labelLighter: 'Briquet ou allumettes',
    labelAerosol: 'Contenance indiquée d’un aérosol / cosmétique (ml, 0 si aucun)',
    labelBlade: 'Longueur de lame d’un couteau / ciseaux (mm, 0 si aucun)',
    checkBtn: 'Vérifier la conformité',
    computedWhLabel: 'Énergie calculée',
    unlabeledLabel: 'Non étiqueté / invalide',
    legMatrixHeading: 'Statut de la batterie par mode de transport',
    legDomesticShort: 'Vol intérieur Chine',
    legIntlShort: 'Vol international direct',
    legHsrShort: 'TGV chinois (12306)',
    statusAllowed: 'Autorisé (cabine seule)',
    statusApproval: 'Accord compagnie (max 2)',
    statusBlocked: 'Refusé / risque confiscation',
    carryOnBanner:
      'Règle aviation impérative : JAMAIS en bagage en soute, et batterie éteinte pendant tout le vol.',
    itemChecksHeading: 'Articles associés : Vol intérieur vs TGV',
    itemLabels: {
      lighter: 'Briquets / allumettes',
      aerosol: 'Aérosols / cosmétiques (ml)',
      blade: 'Lames / ciseaux (mm)',
    },
    itemStatusLabels: {
      allowed: 'Aucun déclaré / conforme',
      restricted: 'Autorisé sous plafond (voir tableau)',
      blocked: 'Interdit en cabine / bagage à main',
    },
    itemFlightCol: 'Vol intérieur (CAAC)',
    itemHsrCol: 'TGV chinois (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: 'Interdit (sans étiquette)',
        title: 'Batterie sans marquage Wh/mAh interdite en avion et en train',
        body: 'Les contrôles aériens et ferroviaires refusent toute batterie lithium sans marquage lisible.',
      },
      prohibited_over_160wh: {
        badge: 'Strictement interdit (> 160 Wh)',
        title: 'Dépasse 160 Wh — interdit sur tous les vols et trains',
        body: 'Au-delà de 160 Wh, la batterie est interdite en cabine comme en soute et dépasse la limite TGV de 100 Wh.',
      },
      prohibited_recalled_batch: {
        badge: 'Lot rappelé interdit',
        title: 'Les modèles ou lots rappelés sont interdits',
        body: 'La directive CAAC du 28 juin 2025 interdit strictement tout lot faisant l’objet d’un rappel fabricant.',
      },
      blocked_domestic_flight_3c: {
        badge: 'Refusé en vol intérieur',
        title: 'Sera confisquée au contrôle d’un vol intérieur chinois (3C obligatoire)',
        body: 'Sans logo 3C (CCC) lisible et hors rappel, l’embarquement sur vol intérieur est refusé ; CE, FCC, UL et PSE ne sont pas acceptés et la soute est interdite.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: 'Plafond 2 unités dépassé',
        title: 'Maximum 2 batteries entre 100 et 160 Wh (avec accord compagnie)',
        body: 'Limitez à 2 unités avec accord préalable de la compagnie ; notez que le TGV interdit > 100 Wh.',
      },
      airline_approval_required_max_2: {
        badge: 'Accord compagnie · Interdit en TGV',
        title: '100–160 Wh : accord compagnie requis (max 2) et interdit en TGV',
        body: 'Autorisé en cabine uniquement avec accord préalable (et logo 3C en vol intérieur), mais refusé en TGV (> 100 Wh).',
      },
      caution_unit_count_over_2: {
        badge: 'Plus de 2 unités',
        title: 'Plus de 2 batteries — vérifiez la limite de la compagnie',
        body: 'La limite courante en Chine est de 2 batteries conformes par passager.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: 'Vol intl / TGV seul · Pas de vol intérieur',
        title: '≤ 100 Wh pour TGV / vol international direct — interdit en vol intérieur',
        body: 'Sans logo 3C, n’emportez pas cette batterie sur un vol intérieur chinois. En TGV, la règle porte surtout sur l’étiquetage clair et ≤ 100 Wh, sous réserve du contrôle sur place.',
      },
      pass_carryon_only: {
        badge: 'Conforme (cabine uniquement)',
        title: 'Conforme aux normes CAAC 3C, Wh et TGV chinois',
        body: 'Gardez-la en bagage cabine uniquement, marquage 3C/Wh lisible, et éteinte en vol.',
      },
    },
    communityTipBadge: 'Retour communauté (non officiel)',
    communityTipHeading: 'Solution pratique si votre batterie n’a pas le logo 3C',
    communityTipBody:
      'Pour les vols intérieurs, de nombreux voyageurs laissent leur batterie étrangère chez eux et achètent une batterie 3C sur place ou louent des batteries partagées via Alipay/WeChat. Observation communautaire uniquement.',
    refTableHeading: 'Table de conversion mAh ↔ Wh (à 3,7 V)',
    refTableHeaders: ['Capacité (mAh)', 'Tension', 'Wh', 'Vol intérieur (CAAC)', 'TGV chinois (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤ 100 Wh : cabine (3C requis en vol intérieur)',
      airline_approval: '100–160 Wh : accord compagnie (max 2)',
      prohibited: '> 160 Wh : strictement interdit',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤ 100 Wh : autorisé si étiqueté',
      prohibited_over_100wh: '> 100 Wh : interdit en train',
    },
    compareTableHeading: 'Comparatif sécurité : Vol intérieur (CAAC) vs TGV (NRA)',
    compareTableHeaders: ['Article / Règle', 'Vol intérieur (CAAC)', 'TGV chinois (NRA / 12306)'],
    compareTableRows: [
      ['Logo 3C (CCC)', 'Logo 3C net obligatoire depuis 28/06/2025 ; CE/FCC/UL refusés', 'Étiquetage net + ≤ 100 Wh (3C non exigé)'],
      ['Batteries Wh & soute', '≤ 100 Wh cabine ; 100–160 Wh accord max 2 ; > 160 Wh interdit ; jamais en soute', '≤ 100 Wh par unité ; sans étiquette interdit'],
      ['Briquets & allumettes', 'Interdits en cabine ET en soute', 'Jusqu’à 2 briquets ordinaires ; tabac/vape interdits à bord'],
      ['Aérosols & cosmétiques', 'Cosmétiques ≤ 100 ml (contenance indiquée, 1 par type)', 'Aérosols ≤ 150 ml/flacon (1 par type, 600 ml au total)'],
      ['Couteaux & ciseaux', 'Interdits en cabine', 'Lames > 60 mm interdites en bagage à main'],
      ['Alcools', 'Interdits en cabine (soute selon règles compagnie)', 'Scellés 24–70 % alc. max 3 000 ml ; > 70 % interdit'],
    ],
    disclaimerHeading: 'Avertissement réglementaire',
    disclaimerBody:
      'Basé sur les textes publics CAAC et NRA. Les agents de sûreté sur place conservent la décision finale.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'Directive CAAC : obligation 3C sur les vols intérieurs (26/06/2025)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        'Beijing Gov (EN) : règle 3C en vigueur le 28/06/2025',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        'Shanghai Gov (EN) : règles 3C et 100/160 Wh',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        'NRA : catalogue des articles interdits/limités en train',
    },
    relatedHeading: 'Vous hésitez entre vol intérieur et TGV en Chine ?',
    relatedDesc: 'Comparez les temps porte-à-porte sur 35 axes ou calculez l’ouverture 12306 à J-15.',
    relatedTrainFlightBtn: 'Comparer TGV vs avion',
    relatedRail12306Btn: 'Ouvrir le calendrier 12306',
    faqs: [
      {
        q: 'Le marquage CE européen suffit-il pour un vol intérieur chinois ?',
        a: 'Non. Depuis le 28 juin 2025, la CAAC exige un logo 3C (CCC) lisible sur tous les vols intérieurs chinois ; CE, FCC, UL et PSE ne sont pas acceptés.',
      },
      {
        q: 'Puis-je mettre une batterie sans 3C en soute ?',
        a: 'Non, les batteries externes au lithium sont strictement interdites en soute sur tous les vols.',
      },
      {
        q: 'Comment convertir mAh en Wh ?',
        a: 'Wh = mAh × 3,7 V ÷ 1 000. Par exemple, 20 000 mAh = 74 Wh (sous la limite de 100 Wh).',
      },
      {
        q: 'Les briquets sont-ils autorisés en avion ou en TGV en Chine ?',
        a: 'Ils sont totalement interdits en avion (cabine et soute) en Chine, mais jusqu’à 2 briquets ordinaires sont tolérés en TGV (fumer/vapoter est interdit à bord).',
      },
    ],
  },
  es: {
    seoTitle: 'Verificador de batería externa 3C CAAC y seguridad aérea/tren China — Go2China',
    seoDesc:
      'Comprueba si tu power bank cumple la norma 3C (CCC) obligatoria en vuelos nacionales de China (CAAC), los límites 100Wh/160Wh y la diferencia entre avión y tren.',
    eyebrow: 'Normas CAAC 3C y ferrocarril NRA · Verificadas',
    heading: 'Verificador de batería 3C, vuelos nacionales y seguridad en tren',
    answerFirst:
      'Desde el 28 de junio de 2025, la CAAC prohíbe en todos los vuelos nacionales de China continental cualquier power bank sin logotipo 3C (CCC) legible o de lotes retirados; los sellos CE, FCC, UL y PSE NO sustituyen al 3C. Solo equipaje de mano (≤100Wh estándar; 100–160Wh aprobación aerolínea máx. 2; >160Wh prohibido; tren ≤100Wh) y apagado en vuelo.',
    lastVerifiedLabel: 'Reglas verificadas',
    stepLegs: '1. ¿Qué trayectos incluye tu viaje por China?',
    legDomestic: 'Incluye vuelo nacional en China continental (o conexión interna)',
    legIntlOnly: 'Solo vuelo internacional directo hacia/desde China',
    legHsr: 'Tren de alta velocidad (G/D/C) o tren convencional',
    step3c: '2. ¿Tiene tu power bank un logotipo ovalado CCC (3C) legible?',
    markYes: 'Sí — marca 3C (CCC) clara y legible',
    markNo: 'No — solo CE / FCC / UL / PSE o sin marca 3C',
    markFaded: 'Marca 3C borrosa o desgastada',
    stepRecall: '3. ¿Pertenece a un lote retirado por el fabricante?',
    recallNo: 'No — comprobado fuera de retirada',
    recallYes: 'Sí — modelo o lote retirado',
    recallUnsure: 'No estoy seguro / sin comprobar',
    stepMode: '4. Cálculo de energía (Wh = mAh × V ÷ 1000)',
    modeMah: 'Introducir mAh y voltaje (3,7 V por defecto)',
    modeWh: 'Introducir Wh impresos directamente',
    labelMah: 'Capacidad (mAh)',
    labelVoltage: 'Voltaje de celda (V, suele ser 3,7 V)',
    labelWh: 'Energía impresa (Wh)',
    labelUnits: 'Número de baterías transportadas',
    stepExtraItems: '5. Opcional: artículos de seguridad (Avión vs Tren)',
    labelLighter: 'Llevo encendedor o fósforos',
    labelAerosol: 'Tamaño impreso de spray / cosmético (ml, 0 si ninguno)',
    labelBlade: 'Largo de hoja de navaja / tijera (mm, 0 si ninguno)',
    checkBtn: 'Comprobar cumplimiento',
    computedWhLabel: 'Energía calculada',
    unlabeledLabel: 'Sin etiqueta / inválido',
    legMatrixHeading: 'Resultado del power bank por transporte',
    legDomesticShort: 'Vuelo nacional China',
    legIntlShort: 'Vuelo internacional directo',
    legHsrShort: 'Tren alta velocidad (12306)',
    statusAllowed: 'Permitido (solo cabina)',
    statusApproval: 'Aprobación aerolínea (máx. 2)',
    statusBlocked: 'Bloqueado / alto riesgo de confiscación',
    carryOnBanner:
      'Regla aérea obligatoria: NUNCA factures baterías externas en bodega y mantenlas apagadas durante todo el vuelo.',
    itemChecksHeading: 'Artículos adicionales: Vuelo nacional vs Tren',
    itemLabels: {
      lighter: 'Encendedores / fósforos',
      aerosol: 'Sprays / cosméticos (ml)',
      blade: 'Navajas / tijeras (mm)',
    },
    itemStatusLabels: {
      allowed: 'Libre / no declarado',
      restricted: 'Permitido bajo límite (ver tabla)',
      blocked: 'Prohibido en cabina / mano',
    },
    itemFlightCol: 'Vuelo nacional (CAAC)',
    itemHsrCol: 'Tren alta velocidad (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: 'Prohibido (sin etiqueta)',
        title: 'Baterías sin etiquetado Wh/mAh prohibidas en avión y tren',
        body: 'Tanto aeropuertos como estaciones prohíben baterías sin capacidad o Wh claramente impresos.',
      },
      prohibited_over_160wh: {
        badge: 'Prohibido (>160Wh)',
        title: 'Supera 160Wh — prohibido en todos los vuelos y trenes',
        body: 'No puede viajar en cabina ni facturado y supera además el tope de 100Wh del tren.',
      },
      prohibited_recalled_batch: {
        badge: 'Lote retirado prohibido',
        title: 'Los lotes retirados por el fabricante están prohibidos',
        body: 'La orden CAAC del 28 de junio de 2025 prohíbe embarcar baterías de lotes retirados.',
      },
      blocked_domestic_flight_3c: {
        badge: 'Bloqueado en vuelos internos',
        title: 'Será retenido en seguridad de vuelos nacionales chinos (3C obligatorio)',
        body: 'Se exige marca 3C (CCC) intacta y fuera de retirada. Los sellos CE, FCC, UL o PSE no sirven y está prohibido facturarlo.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: 'Supera tope de 2 unidades',
        title: 'Máximo 2 unidades en el tramo 100–160Wh (con permiso aerolínea)',
        body: 'Reduce a 2 unidades con autorización previa; recuerda que el tren prohíbe >100Wh.',
      },
      airline_approval_required_max_2: {
        badge: 'Permiso aerolínea · Prohibido en tren',
        title: '100–160Wh requiere permiso de aerolínea (máx. 2) y supera el tope del tren',
        body: 'Los vuelos permiten hasta 2 unidades con permiso previo (y 3C en vuelos internos), pero el ferrocarril limita cada unidad a ≤100Wh.',
      },
      caution_unit_count_over_2: {
        badge: 'Más de 2 unidades',
        title: 'Más de 2 baterías — revisa el tope por pasajero',
        body: 'El límite habitual en aviación china es de 2 unidades conformes por pasajero.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: 'Solo intl / tren · NO vuelo nacional',
        title: '≤100Wh válido para tren o vuelo internacional directo — prohibido en vuelos internos',
        body: 'Al no llevar 3C, no lo embarques en vuelos nacionales dentro de China. En tren prevalece etiqueta clara y ≤100Wh, sujeto a criterio del control.',
      },
      pass_carryon_only: {
        badge: 'Conforme (solo cabina)',
        title: 'Cumple la norma 3C de CAAC, límite Wh y reglas del tren',
        body: 'Llévalo solo en equipaje de mano, nunca facturado, y apagado durante el vuelo.',
      },
    },
    communityTipBadge: 'Experiencia comunitaria (no oficial)',
    communityTipHeading: 'Alternativa práctica si tu power bank extranjero no tiene 3C',
    communityTipBody:
      'Quienes toman vuelos internos suelen comprar un power bank con sello 3C al llegar o alquilar baterías compartidas con Alipay/WeChat en centros comerciales y estaciones. Referencia comunitaria.',
    refTableHeading: 'Tabla rápida mAh ↔ Wh (a 3,7 V)',
    refTableHeaders: ['Capacidad (mAh)', 'Voltaje', 'Wh', 'Vuelo (CAAC)', 'Tren alta velocidad (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤100Wh: mano (3C obligatorio en vuelos internos)',
      airline_approval: '100–160Wh: permiso aerolínea (máx. 2)',
      prohibited: '>160Wh: estrictamente prohibido',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100Wh: permitido con etiqueta clara',
      prohibited_over_100wh: '>100Wh: prohibido en tren',
    },
    compareTableHeading: 'Seguridad: Vuelo nacional (CAAC) vs Tren alta velocidad (NRA)',
    compareTableHeaders: ['Artículo / Regla', 'Vuelo nacional (CAAC)', 'Tren alta velocidad (NRA / 12306)'],
    compareTableRows: [
      ['Logo 3C (CCC)', 'Obligatorio y legible desde 2025-06-28; CE/FCC/UL no válidos', 'Etiqueta clara y ≤100Wh (3C no exigido)'],
      ['Power bank Wh y bodega', '≤100Wh mano; 100–160Wh permiso máx. 2; >160Wh prohibido; nunca facturado', '≤100Wh por unidad; sin etiqueta prohibido'],
      ['Encendedores y fósforos', 'Prohibidos en cabina Y en bodega', 'Hasta 2 encendedores comunes; prohibido fumar/vapear a bordo'],
      ['Sprays y cosméticos', 'Cosméticos ≤100 ml capacidad impresa (1 por tipo)', 'Aerosoles ≤150 ml/envase (1 por tipo, ≤600 ml total)'],
      ['Navajas y tijeras', 'Prohibidas en cabina', 'Hojas >60 mm prohibidas en equipaje de mano'],
      ['Alcohol', 'Prohibido en cabina (facturado según aerolínea)', 'Sellado 24%–70% máx. 3.000 ml; >70% prohibido'],
    ],
    disclaimerHeading: 'Aviso oficial de seguridad',
    disclaimerBody:
      'Basado en normas públicas de CAAC y NRA. El personal de seguridad en aeropuerto o estación tiene la decisión final.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'Directiva CAAC: marca 3C obligatoria en vuelos nacionales (2025-06-26)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        'Beijing Gov (EN): vigencia regla 3C desde 2025-06-28',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        'Shanghai Gov (EN): reglas 3C y 100Wh / 160Wh',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        'NRA: catálogo de artículos prohibidos y restringidos en tren',
    },
    relatedHeading: '¿Comparando vuelo nacional y tren de alta velocidad?',
    relatedDesc: 'Compara tiempos puerta a puerta en 35 rutas o calcula el lanzamiento 12306 a 15 días.',
    relatedTrainFlightBtn: 'Comparar tren vs avión',
    relatedRail12306Btn: 'Abrir calendario 12306',
    faqs: [
      {
        q: '¿Sirven las marcas CE, FCC o UL en vuelos nacionales de China?',
        a: 'No. Desde el 28 de junio de 2025 la CAAC exige un sello 3C (CCC) legible en vuelos internos chinos.',
      },
      {
        q: '¿Puedo facturar un power bank sin 3C en la maleta?',
        a: 'No. Las baterías de litio portátiles están estrictamente prohibidas en bodega en todos los vuelos.',
      },
      {
        q: '¿Cómo convierto mAh a Wh?',
        a: 'Multiplica mAh por 3,7 V y divide entre 1.000. Ejemplo: 20.000 mAh = 74Wh.',
      },
      {
        q: '¿Se permiten encendedores en avión o tren en China?',
        a: 'En vuelos chinos están prohibidos en cabina y bodega; en trenes de alta velocidad se permiten hasta 2 encendedores comunes, pero está prohibido fumar o vapear.',
      },
    ],
  },
  ru: {
    seoTitle: 'Проверка пауэрбанка 3C (CAAC) для авиарейсов и ВСМ Китая — Go2China',
    seoDesc:
      'Проверьте соответствие пауэрбанка обязательной маркировке 3C (CCC) на внутренних рейсах Китая (с 28.06.2025), лимитам 100/160 Вт·ч и правилам досмотра ВСМ vs самолёт.',
    eyebrow: 'Правила CAAC 3C и ж/д NRA · Проверено',
    heading: 'Проверка 3C пауэрбанка, внутренних рейсов и досмотра ВСМ Китая',
    answerFirst:
      'С 28 июня 2025 года CAAC запрещает на всех внутренних рейсах материкового Китая пауэрбанки без чёткого знака 3C (CCC) или из отозванных партий; маркировки CE, FCC, UL и PSE НЕ заменяют 3C. Только ручная кладь (≤100 Вт·ч без согласования; 100–160 Вт·ч до 2 шт. с разрешением авиакомпании; >160 Вт·ч запрещено; в ВСМ ≤100 Вт·ч) и выключено в полёте.',
    lastVerifiedLabel: 'Правила проверены',
    stepLegs: '1. Какие виды транспорта есть в маршруте по Китаю?',
    legDomestic: 'Внутренний авиарейс по Китаю (включая внутренний стыковочный сегмент)',
    legIntlOnly: 'Только прямой международный рейс в/из Китая',
    legHsr: 'Высокоскоростной (G/D/C) или обычный поезд Китая',
    step3c: '2. Есть ли на корпусе чёткий овальный знак CCC (3C)?',
    markYes: 'Да — чёткий, читаемый знак 3C (CCC)',
    markNo: 'Нет — только CE / FCC / UL / PSE или без 3C',
    markFaded: 'Знак 3C стёрт / нечитаем',
    stepRecall: '3. Относится ли модель к отозванной партии?',
    recallNo: 'Нет — проверено, не отзывалась',
    recallYes: 'Да — отозванная модель/партия',
    recallUnsure: 'Не уверен / не проверял',
    stepMode: '4. Расчёт ёмкости (Вт·ч = мА·ч × В ÷ 1000)',
    modeMah: 'Ввести мА·ч и напряжение (обычно 3,7 В)',
    modeWh: 'Ввести указанные Вт·ч напрямую',
    labelMah: 'Ёмкость (мА·ч)',
    labelVoltage: 'Напряжение элемента (В, обычно 3,7 В)',
    labelWh: 'Указанная энергия (Вт·ч)',
    labelUnits: 'Количество пауэрбанков',
    stepExtraItems: '5. Дополнительно: проверка сопутствующих предметов (Самолёт vs ВСМ)',
    labelLighter: 'Везу зажигалку или спички',
    labelAerosol: 'Объём баллончика/косметики на этикетке (мл, 0 если нет)',
    labelBlade: 'Длина лезвия ножа/ножниц (мм, 0 если нет)',
    checkBtn: 'Проверить допуск к досмотру',
    computedWhLabel: 'Расчётная энергия',
    unlabeledLabel: 'Без маркировки / неверно',
    legMatrixHeading: 'Статус пауэрбанка по видам транспорта',
    legDomesticShort: 'Внутренний рейс КНР',
    legIntlShort: 'Прямой международный рейс',
    legHsrShort: 'Поезд ВСМ (12306)',
    statusAllowed: 'Разрешено (только ручная кладь)',
    statusApproval: 'Согласование авиакомпании (до 2 шт.)',
    statusBlocked: 'Запрещено / высокий риск изъятия',
    carryOnBanner:
      'Строгое авиаправило: НИКОГДА не сдавайте пауэрбанк в багаж и держите его выключенным весь полёт.',
    itemChecksHeading: 'Сопутствующие предметы: Внутренний рейс vs ВСМ',
    itemLabels: {
      lighter: 'Зажигалки / спички',
      aerosol: 'Аэрозоли / косметика (мл)',
      blade: 'Ножи / ножницы (мм)',
    },
    itemStatusLabels: {
      allowed: 'Нет / в норме',
      restricted: 'Допускается в лимите (см. таблицу)',
      blocked: 'Запрещено в ручной клади',
    },
    itemFlightCol: 'Внутренний рейс (CAAC)',
    itemHsrCol: 'Поезд ВСМ (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: 'Запрещено (без маркировки)',
        title: 'Пауэрбанки без читаемой маркировки Вт·ч/мА·ч запрещены везде',
        body: 'Контроль в аэропортах и на вокзалах Китая не пропускает аккумуляторы без чётких характеристик.',
      },
      prohibited_over_160wh: {
        badge: 'Строго запрещено (>160 Вт·ч)',
        title: 'Превышен предел 160 Вт·ч — запрещено на всех рейсах и поездах',
        body: 'Такие батареи запрещены и в салоне, и в багаже, а также превышают ж/д лимит 100 Вт·ч.',
      },
      prohibited_recalled_batch: {
        badge: 'Отозванная партия запрещена',
        title: 'Пауэрбанки из отозванных партий запрещены к провозу',
        body: 'Директива CAAC от 28.06.2025 строго запрещает провоз отозванных моделей.',
      },
      blocked_domestic_flight_3c: {
        badge: 'Запрещено на внутренних рейсах',
        title: 'Не пройдёт досмотр на внутреннем рейсе Китая (обязателен знак 3C)',
        body: 'С 28.06.2025 требуется чёткий логотип 3C (CCC) без отзыва. CE/FCC/UL/PSE не принимаются, а сдача в багаж запрещена.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: 'Более 2 штук',
        title: 'В диапазоне 100–160 Вт·ч максимум 2 шт. (с разрешения авиакомпании)',
        body: 'Сократите до 2 шт. и согласуйте с перевозчиком; в поездах ВСМ >100 Вт·ч запрещено.',
      },
      airline_approval_required_max_2: {
        badge: 'Нужно разрешение · Запрещено в ВСМ',
        title: '100–160 Вт·ч: требуется согласие авиакомпании (до 2 шт.), в ВСМ запрещено',
        body: 'В самолёт допускается до 2 шт. с предварительным одобрением (и знаком 3C на внутренних рейсах), но в поездах лимит ≤100 Вт·ч.',
      },
      caution_unit_count_over_2: {
        badge: 'Превышено 2 шт.',
        title: 'Более 2 пауэрбанков — проверьте лимит перевозчика',
        body: 'Обычно на авиарейсах КНР допускается не более 2 устройств на пассажира.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: 'Только междунар./ВСМ · БЕЗ внутр. рейсов',
        title: '≤100 Вт·ч подходит для ВСМ/прямого междунар. рейса — но не для внутренних перелётов',
        body: 'Без знака 3C не берите устройство на внутренние перелёты по Китаю. На вокзалах обычно проверяют читаемую маркировку и ≤100 Вт·ч.',
      },
      pass_carryon_only: {
        badge: 'Соответствует (ручная кладь)',
        title: 'Соответствует правилам CAAC 3C, лимиту Вт·ч и досмотру ВСМ',
        body: 'Перевозите только в ручной клади (не в багаже) и не используйте во время полёта.',
      },
    },
    communityTipBadge: 'Опыт путешественников (неофициально)',
    communityTipHeading: 'Практическое решение, если нет знака 3C',
    communityTipBody:
      'При наличии внутренних перелётов туристы оставляют несертифицированные 3C батареи дома и покупают компактный 3C-пауэрбанк по прилёте либо арендуют общие пауэрбанки через Alipay/WeChat. Итоговое решение за сотрудниками досмотра.',
    refTableHeading: 'Таблица пересчёта мА·ч ↔ Вт·ч (при 3,7 В)',
    refTableHeaders: ['Ёмкость (мА·ч)', 'Напряжение', 'Вт·ч', 'Авиаправило (CAAC)', 'Поезд ВСМ (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤100 Вт·ч: ручная кладь (3C обязателен на внутр. рейсах)',
      airline_approval: '100–160 Вт·ч: согласие авиакомпании (макс. 2)',
      prohibited: '>160 Вт·ч: строго запрещено',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100 Вт·ч: разрешено с чёткой этикеткой',
      prohibited_over_100wh: '>100 Вт·ч: запрещено в поездах',
    },
    compareTableHeading: 'Сравнение правил досмотра: Внутренний рейс (CAAC) vs ВСМ (NRA)',
    compareTableHeaders: ['Предмет / Правило', 'Внутренний рейс (CAAC)', 'Поезд ВСМ (NRA / 12306)'],
    compareTableRows: [
      ['Маркировка 3C (CCC)', 'Обязательный чёткий знак 3C с 28.06.2025; CE/FCC/UL не подходят', 'Чёткая маркировка + ≤100 Вт·ч (3C не требуется)'],
      ['Вт·ч и багаж', '≤100 Вт·ч кладь; 100–160 до 2 с одобрением; >160 запрещено; в багаж нельзя', '≤100 Вт·ч за штуку; без маркировки запрещено'],
      ['Зажигалки и спички', 'Полностью запрещены и в салоне, и в багаже', 'До 2 обычных зажигалок; курение и вейп в поезде запрещены'],
      ['Спреи и косметика', 'Косметика ≤100 мл по объёму флакона (1 на вид)', 'Аэрозоли ≤150 мл/флакон (1 на вид, всего ≤600 мл)'],
      ['Ножи и ножницы', 'Запрещены в салоне', 'Лезвия >60 мм запрещены в ручной клади'],
      ['Алкоголь', 'Запрещён в салоне (в багаж по правилам авиакомпании)', 'Заводская упаковка 24–70% до 3 000 мл; >70% запрещено'],
    ],
    disclaimerHeading: 'Официальное уведомление о безопасности',
    disclaimerBody:
      'Составлено по открытым регламентам CAAC и NRA. Окончательное решение всегда принимает инспектор службы безопасности на месте.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'Директива CAAC: обязательная маркировка 3C на внутренних рейсах (26.06.2025)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        'Beijing Gov (EN): правило 3C с 28.06.2025',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        'Shanghai Gov (EN): нормы 3C и 100/160 Вт·ч',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        'NRA: перечень запрещённых и ограниченных предметов на ж/д',
    },
    relatedHeading: 'Выбираете между внутренним перелётом и ВСМ?',
    relatedDesc: 'Сравните время «от двери до двери» на 35 маршрутах или откройте календарь 12306.',
    relatedTrainFlightBtn: 'Сравнить поезд и самолёт',
    relatedRail12306Btn: 'Открыть календарь 12306',
    faqs: [
      {
        q: 'Подойдут ли знаки CE, FCC или UL на внутренних рейсах Китая?',
        a: 'Нет. С 28 июня 2025 года CAAC требует чёткий китайский знак сертификации 3C (CCC) на всех внутренних рейсах.',
      },
      {
        q: 'Можно ли сдать пауэрбанк без 3C в багаж?',
        a: 'Нет, перевозка пауэрбанков в зарегистрированном багаже строго запрещена.',
      },
      {
        q: 'Как перевести мА·ч в Вт·ч?',
        a: 'Умножьте мА·ч на 3,7 В и разделите на 1 000. Например, 20 000 мА·ч = 74 Вт·ч.',
      },
      {
        q: 'Можно ли провозить зажигалку в самолёте или поезде в Китае?',
        a: 'На китайских авиарейсах зажигалки запрещены и в салоне, и в багаже; в поездах ВСМ допускается до 2 обычных зажигалок (курение запрещено).',
      },
    ],
  },
  de: {
    seoTitle: 'China 3C-Powerbank & CAAC-Flug-/Zugsicherheitsprüfer — Go2China',
    seoDesc:
      'Prüfen Sie Chinas obligatorische 3C-(CCC)-Powerbank-Regel auf Inlandsflügen (seit 28.06.2025), 100Wh/160Wh-Grenzen sowie Unterschiede zwischen Flug und Hochgeschwindigkeitszug.',
    eyebrow: 'CAAC 3C- & NRA-Bahnregeln · Offiziell geprüft',
    heading: 'China 3C-Powerbank-, Inlandsflug- & HSR-Sicherheitsprüfer',
    answerFirst:
      'Seit dem 28. Juni 2025 verbietet die CAAC auf allen chinesischen Inlandsflügen Powerbanks ohne klares 3C-(CCC)-Prüfzeichen oder aus Rückrufchargen; CE, FCC, UL und PSE ersetzen kein 3C. Nur Handgepäck (≤100Wh regulär; 100–160Wh max. 2 mit Airline-Genehmigung; >160Wh verboten; HSR max. 100Wh) und während des Fluges ausgeschaltet.',
    lastVerifiedLabel: 'Regeln geprüft am',
    stepLegs: '1. Welche Verkehrsmittel umfasst Ihre China-Reise?',
    legDomestic: 'Chinesischer Inlandsflug (inkl. innerchinesischem Anschlussflug)',
    legIntlOnly: 'Nur direkter internationaler Flug von/nach China',
    legHsr: 'Chinesischer Hochgeschwindigkeitszug (G/D/C) oder Fernzug',
    step3c: '2. Trägt das Gehäuse ein klares ovales CCC-(3C)-Zeichen?',
    markYes: 'Ja — klares, lesbares 3C-(CCC)-Zeichen',
    markNo: 'Nein — nur CE / FCC / UL / PSE oder kein 3C',
    markFaded: 'Verblasstes / unleserliches 3C-Zeichen',
    stepRecall: '3. Gehört das Modell zu einer Hersteller-Rückrufcharge?',
    recallNo: 'Nein — geprüft, kein Rückruf',
    recallYes: 'Ja — Rückrufmodell / -charge',
    recallUnsure: 'Unsicher / nicht geprüft',
    stepMode: '4. Energieberechnung (Wh = mAh × V ÷ 1000)',
    modeMah: 'mAh & Spannung eingeben (Standard 3,7 V)',
    modeWh: 'Aufgedruckte Wh direkt eingeben',
    labelMah: 'Kapazität (mAh)',
    labelVoltage: 'Zellspannung (V, meist 3,7 V)',
    labelWh: 'Aufgedruckte Energie (Wh)',
    labelUnits: 'Anzahl mitgeführter Powerbanks',
    stepExtraItems: '5. Optional: Begleitgegenstände prüfen (Flug vs. Zug)',
    labelLighter: 'Feuerzeug oder Streichhölzer dabei',
    labelAerosol: 'Aufgedruckte Behältergröße Spray / Kosmetik (ml, 0 wenn keins)',
    labelBlade: 'Klingenlänge Taschenmesser / Schere (mm, 0 wenn keins)',
    checkBtn: 'Sicherheitsregeln prüfen',
    computedWhLabel: 'Berechnete Nennenergie',
    unlabeledLabel: 'Unbeschriftet / ungültig',
    legMatrixHeading: 'Powerbank-Status nach Verkehrsmittel',
    legDomesticShort: 'Inlandsflug China',
    legIntlShort: 'Direkter Intl.-Flug',
    legHsrShort: 'Hochgeschwindigkeitszug',
    statusAllowed: 'Erlaubt (nur Handgepäck)',
    statusApproval: 'Airline-Freigabe (max. 2)',
    statusBlocked: 'Verboten / hohes Beschlagnahmerisiko',
    carryOnBanner:
      'Zwingende Luftfahrtregel: Powerbanks NIEMALS ins Aufgabegepäck geben und während des gesamten Fluges ausgeschaltet lassen.',
    itemChecksHeading: 'Begleitgegenstände: Inlandsflug vs. Hochgeschwindigkeitszug',
    itemLabels: {
      lighter: 'Feuerzeuge / Streichhölzer',
      aerosol: 'Sprays / Kosmetik (ml)',
      blade: 'Messer / Scheren (mm)',
    },
    itemStatusLabels: {
      allowed: 'Frei / nicht angegeben',
      restricted: 'Im Rahmen erlaubt (siehe Tabelle)',
      blocked: 'Im Handgepäck verboten',
    },
    itemFlightCol: 'Inlandsflug (CAAC)',
    itemHsrCol: 'Hochgeschwindigkeitszug (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: 'Verboten (ohne Aufdruck)',
        title: 'Unbeschriftete Powerbanks sind in Flugzeug und Zug verboten',
        body: 'Ohne lesbare Wh- oder mAh/V-Angaben werden Akkus an Flughafen- und Bahnhofskontrollen abgewiesen.',
      },
      prohibited_over_160wh: {
        badge: 'Streng verboten (>160Wh)',
        title: 'Über 160Wh — auf allen Flügen und Zügen verboten',
        body: 'Über 160Wh ist weder im Hand- noch im Aufgabegepäck zulässig und überschreitet das Bahnlimit von 100Wh.',
      },
      prohibited_recalled_batch: {
        badge: 'Rückrufcharge verboten',
        title: 'Zurückgerufene Modelle/Chargen sind verboten',
        body: 'Die CAAC-Anordnung vom 28.06.2025 schließt Rückrufchargen strikt aus.',
      },
      blocked_domestic_flight_3c: {
        badge: 'Auf Inlandsflügen blockiert',
        title: 'Wird an der Inlandsflug-Kontrolle in China abgewiesen (3C-Pflicht)',
        body: 'Seit 28.06.2025 ist ein klares 3C-(CCC)-Zeichen zwingend; CE, FCC, UL und PSE genügen nicht und Aufgabegepäck ist verboten.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: 'Über 2-Stück-Limit',
        title: 'Maximal 2 Stück zwischen 100 und 160Wh (mit Airline-Freigabe)',
        body: 'Auf max. 2 Stück reduzieren und vorab genehmigen lassen; im Zug sind >100Wh verboten.',
      },
      airline_approval_required_max_2: {
        badge: 'Airline-Freigabe · Im Zug verboten',
        title: '100–160Wh braucht Airline-Freigabe (max. 2) und übersteigt HSR-Limit (100Wh)',
        body: 'Auf Flügen mit Vorabgenehmigung (und 3C im Inland) erlaubt, im chinesischen Zug jedoch ab >100Wh verboten.',
      },
      caution_unit_count_over_2: {
        badge: 'Über 2 Stück',
        title: 'Mehr als 2 Powerbanks — Stückzahlgrenze der Airline prüfen',
        body: 'In China gilt meist ein Limit von 2 konformen Powerbanks pro Passagier.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: 'Nur Intl. / Zug · KEIN Inlandsflug',
        title: '≤100Wh nur für Zug / direkten Intl.-Flug — auf chinesischen Inlandsflügen verboten',
        body: 'Ohne 3C-Logo nicht auf Inlandsflügen mitführen. Bei Zügen zählen vor allem lesbare Angaben und ≤100Wh; das Sicherheitspersonal entscheidet vor Ort.',
      },
      pass_carryon_only: {
        badge: 'Konform (nur Handgepäck)',
        title: 'Erfüllt CAAC-3C-, Wh- und Bahn-Handgepäckregeln',
        body: 'Nur im Handgepäck mitführen (nie aufgeben) und im Flug ausgeschaltet lassen.',
      },
    },
    communityTipBadge: 'Community-Erfahrung (nicht offiziell)',
    communityTipHeading: 'Praktische Lösung ohne 3C-Logo',
    communityTipBody:
      'Reisende mit chinesischen Inlandsflügen lassen ausländische Nicht-3C-Akkus zu Hause und kaufen nach Ankunft eine 3C-Powerbank oder leihen Sharing-Powerbanks per Alipay/WeChat. Nur Erfahrungsbericht.',
    refTableHeading: 'Umrechnungstabelle mAh ↔ Wh (bei 3,7 V)',
    refTableHeaders: ['Kapazität (mAh)', 'Spannung', 'Wh', 'Flugregel (CAAC)', 'Hochgeschwindigkeitszug (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤100Wh: Handgepäck (3C im Inland Pflicht)',
      airline_approval: '100–160Wh: Airline-Freigabe (max. 2)',
      prohibited: '>160Wh: strikt verboten',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100Wh: erlaubt mit klarer Angabe',
      prohibited_over_100wh: '>100Wh: im Zug verboten',
    },
    compareTableHeading: 'Sicherheitsregeln: Inlandsflug (CAAC) vs. Hochgeschwindigkeitszug (NRA)',
    compareTableHeaders: ['Gegenstand / Regel', 'Inlandsflug (CAAC)', 'Hochgeschwindigkeitszug (NRA / 12306)'],
    compareTableRows: [
      ['3C-(CCC)-Logo', 'Klares 3C seit 28.06.2025 Pflicht; CE/FCC/UL ungültig', 'Klare Kapazitätsangabe + ≤100Wh (kein 3C gefordert)'],
      ['Powerbank Wh & Gepäck', '≤100Wh Handgepäck; 100–160Wh max. 2 mit Freigabe; >160Wh verboten; nie aufgeben', '≤100Wh pro Stück; unbeschriftet verboten'],
      ['Feuerzeuge & Streichhölzer', 'In Hand- UND Aufgabegepäck streng verboten', 'Bis zu 2 normale Feuerzeuge erlaubt; Rauch-/Vape-Verbot im Zug'],
      ['Sprays & Kosmetik', 'Kosmetik ≤100 ml Behältergröße (1 pro Art)', 'Drucksprays ≤150 ml/Dose (1 pro Art, gesamt ≤600 ml)'],
      ['Messer & Scheren', 'In der Kabine verboten', 'Klingen >60 mm im Handgepäck verboten'],
      ['Alkohol', 'In der Kabine verboten (Aufgabe nach Airline-Regeln)', 'Versiegelt 24–70 % Vol. max. 3.000 ml; >70 % verboten'],
    ],
    disclaimerHeading: 'Sicherheitshinweis',
    disclaimerBody:
      'Zusammengestellt aus öffentlichen CAAC- und NRA-Vorschriften. Vor Ort entscheidet stets das Sicherheitspersonal.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'CAAC-Anordnung: 3C-Powerbank-Pflicht auf Inlandsflügen (26.06.2025)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        'Beijing Gov (EN): 3C-Regel ab 28.06.2025',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        'Shanghai Gov (EN): 3C- & 100/160Wh-Regeln',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        'NRA: Katalog verbotener/beschränkter Bahn-Gegenstände',
    },
    relatedHeading: 'Inlandsflug oder Hochgeschwindigkeitszug vergleichen?',
    relatedDesc: 'Vergleichen Sie 35 Strecken Tür-zu-Tür oder berechnen Sie den 12306-Verkaufsstart.',
    relatedTrainFlightBtn: 'Zug vs. Flug öffnen',
    relatedRail12306Btn: '12306-Kalender öffnen',
    faqs: [
      {
        q: 'Reicht ein europäisches CE-Zeichen auf chinesischen Inlandsflügen?',
        a: 'Nein. Seit dem 28. Juni 2025 verlangt die CAAC ein lesbares chinesisches 3C-(CCC)-Logo auf Inlandsflügen.',
      },
      {
        q: 'Darf eine Powerbank ohne 3C ins Aufgabegepäck?',
        a: 'Nein. Powerbanks und Ersatz-Lithiumakkus sind im Aufgabegepäck weltweit und in China strikt verboten.',
      },
      {
        q: 'Wie rechne ich mAh in Wh um?',
        a: 'mAh × 3,7 V ÷ 1.000. Beispiel: 20.000 mAh = 74 Wh (unter 100 Wh).',
      },
      {
        q: 'Sind Feuerzeuge im Flugzeug oder Zug in China erlaubt?',
        a: 'Im Flugzeug in Hand- und Aufgabegepäck komplett verboten; im Zug bis zu 2 normale Feuerzeuge erlaubt (striktes Rauchverbot an Bord).',
      },
    ],
  },
  ar: {
    seoTitle: 'فاحص شاحن 3C المتنقل وأمن الطيران والقطارات في الصين (CAAC) — Go2China',
    seoDesc:
      'تحقق من مطابقة الشاحن المتنقل لإلزامية شعار 3C (CCC) على الرحلات الداخلية الصينية وحدود 100Wh/160Wh، وقارن قواعد الطيران الداخلي مقابل القطار السريع.',
    eyebrow: 'قواعد CAAC 3C وأمن السكك الحديدية · موثّق',
    heading: 'فاحص شاحن 3C المتنقل وقواعد أمن الطيران الداخلي والقطارات السريعة',
    answerFirst:
      'منذ 28 يونيو 2025، تحظر هيئة الطيران المدني الصينية (CAAC) على جميع الرحلات الداخلية في البر الصيني أي شاحن متنقل يفتقر إلى شعار 3C (CCC) الواضح أو ينتمي لدفعات مسحوبة، ولا تُغني شعارات CE أو FCC أو UL أو PSE عن 3C. يُحمل الشاحن في حقيبة اليد فقط (≤100Wh تلقائياً، 100–160Wh بموافقة الطيران بحد أقصى قطعتين، >160Wh ممنوع، وفي القطار ≤100Wh للقطعة) ويُحظر شحنه أو استخدامه أثناء الرحلة.',
    lastVerifiedLabel: 'تاريخ التحقق من القواعد',
    stepLegs: '1. ما وسائل النقل في رحلتك داخل الصين؟',
    legDomestic: 'تشمل رحلة طيران داخلية في البر الصيني (أو رحلة متابعة داخلية)',
    legIntlOnly: 'رحلة دولية مباشرة من/إلى الصين فقط',
    legHsr: 'قطار صيني فائق السرعة (G/D/C) أو قطار عادي',
    step3c: '2. هل يحمل جسم الشاحن شعار CCC (3C) البيضاوي بوضوح؟',
    markYes: 'نعم — شعار 3C (CCC) واضح ومقروء',
    markNo: 'لا — يحمل CE / FCC / UL / PSE فقط أو بدون 3C',
    markFaded: 'شعار 3C باهت أو غير مقروء',
    stepRecall: '3. هل الطراز ضمن دفعة مسحوبة من الشركة المصنّعة؟',
    recallNo: 'لا — تم التحقق وليس مسحوباً',
    recallYes: 'نعم — طراز أو دفعة مسحوبة',
    recallUnsure: 'غير متأكد / لم أتحقق',
    stepMode: '4. حساب الطاقة المقدّرة (Wh = mAh × V ÷ 1000)',
    modeMah: 'إدخال mAh والجهد (الافتراضي 3.7V)',
    modeWh: 'إدخال قيمة Wh المطبوعة مباشرة',
    labelMah: 'السعة (mAh)',
    labelVoltage: 'جهد الخلية (V، غالباً 3.7V)',
    labelWh: 'الطاقة المطبوعة (Wh)',
    labelUnits: 'عدد الشواحن المتنقلة',
    stepExtraItems: '5. اختياري: فحص المقتنيات الإضافية (الطيران مقابل القطار)',
    labelLighter: 'أحمل ولاّعة أو أعواد ثقاب',
    labelAerosol: 'سعة عبوة البخاخ / مستحضر التجميل المطبوعة (مل، 0 إن لا يوجد)',
    labelBlade: 'طول نصل السكين الجيبية / المقص (مم، 0 إن لا يوجد)',
    checkBtn: 'فحص التوافق الأمني',
    computedWhLabel: 'الطاقة المقدّرة المحسوبة',
    unlabeledLabel: 'غير موسوم / غير صالح',
    legMatrixHeading: 'حالة الشاحن حسب وسيلة النقل',
    legDomesticShort: 'طيران داخلي صيني',
    legIntlShort: 'طيران دولي مباشر',
    legHsrShort: 'القطار السريع (12306)',
    statusAllowed: 'مسموح (حقيبة اليد فقط)',
    statusApproval: 'يتطلب موافقة الطيران (حد 2)',
    statusBlocked: 'محظور / خطر مصادرة مرتفع',
    carryOnBanner: 'قاعدة طيران صارمة: يُمنع وضع الشواحن المتنقلة في الأمتعة المسجلة نهائياً، ويجب إبقاء الشاحن مغلقاً طوال الرحلة.',
    itemChecksHeading: 'المقتنيات الإضافية: الطيران الداخلي مقابل القطار السريع',
    itemLabels: {
      lighter: 'الولاعات / الثقاب',
      aerosol: 'البخاخات / مستحضرات التجميل (مل)',
      blade: 'السكاكين / المقصات (مم)',
    },
    itemStatusLabels: {
      allowed: 'لا يوجد / مسموح',
      restricted: 'مسموح ضمن الحد (انظر الجدول)',
      blocked: 'محظور في المقصورة / حقيبة اليد',
    },
    itemFlightCol: 'الطيران الداخلي (CAAC)',
    itemHsrCol: 'القطار السريع (NRA)',
    verdicts: {
      prohibited_unlabeled: {
        badge: 'محظور (دون وسم)',
        title: 'الشواحن غير الموسومة بـ Wh/mAh ممنوعة في الطائرات والقطارات',
        body: 'يمنع أمن المطارات ومحطات القطار الصينية البطاريات دون بيانات طاقة واضحة.',
      },
      prohibited_over_160wh: {
        badge: 'محظور نهائياً (>160Wh)',
        title: 'يتجاوز 160Wh — ممنوع في جميع الرحلات الجوية والقطارات',
        body: 'ممنوع في حقيبة اليد والأمتعة المسجلة ويتجاوز حد القطار البالغ 100Wh.',
      },
      prohibited_recalled_batch: {
        badge: 'دفعة مسحوبة محظورة',
        title: 'الطرازات أو الدفعات المسحوبة ممنوعة تماماً',
        body: 'يحظر توجيه CAAC الصادر في 28 يونيو 2025 حمل أي شاحن ضمن دفعة مسحوبة.',
      },
      blocked_domestic_flight_3c: {
        badge: 'محظور على الرحلات الداخلية',
        title: 'سيُرفض عند أمن الرحلات الداخلية الصينية (شعار 3C إلزامي)',
        body: 'يجب وجود شعار 3C (CCC) واضح وسليم غير مسحوب؛ لا تُقبل شعارات CE/FCC/UL/PSE ويُمنع شحنه في الأمتعة المسجلة.',
      },
      prohibited_over_2_units_100_160wh: {
        badge: 'يتجاوز حد قطعتين',
        title: 'الحد الأقصى قطعتان ضمن فئة 100–160Wh (بموافقة الطيران)',
        body: 'خفّض العدد إلى قطعتين واحصل على موافقة مسبقة؛ وتذكّر أن القطار السريع يمنع >100Wh.',
      },
      airline_approval_required_max_2: {
        badge: 'موافقة الطيران مطلوبة · ممنوع بالقطار',
        title: 'فئة 100–160Wh تتطلب موافقة مسبقة للطيران (حد 2) وممنوعة بالقطار السريع',
        body: 'تسمح شركات الطيران بقطعتين بموافقة مسبقة (مع 3C للرحلات الداخلية)، بينما يحد القطار السريع كل قطعة بـ ≤100Wh.',
      },
      caution_unit_count_over_2: {
        badge: 'أكثر من قطعتين',
        title: 'أكثر من شاحنين — راجع حد شركة الطيران',
        body: 'الحد المعتاد في الطيران الصيني قطعتان مطابقتان لكل مسافر.',
      },
      pass_intl_and_rail_no_domestic_3c: {
        badge: 'للرحلات الدولية والقطار فقط · ممنوع داخلياً',
        title: '≤100Wh مناسب للقطار أو الرحلة الدولية المباشرة فقط — سيُصادر في الرحلات الداخلية',
        body: 'لا تحمله على أي رحلة طيران داخلية صينية لعدم وجود شعار 3C. في القطارات يُركّز الفحص على الوضوح و≤100Wh والقرار النهائي لموظف الأمن.',
      },
      pass_carryon_only: {
        badge: 'مطابق (حقيبة اليد فقط)',
        title: 'يستوفي معايير CAAC 3C وحدود الطاقة والقطار السريع',
        body: 'احمله في حقيبة اليد فقط (أبداً في الشحن) وأبقِه مغلقاً طوال الرحلة.',
      },
    },
    communityTipBadge: 'خبرة المسافرين (مرجع غير رسمي)',
    communityTipHeading: 'بديل عملي إذا لم يحمل شاحنك شعار 3C',
    communityTipBody:
      'يفضّل المسافرون في الرحلات الداخلية الصينية ترك الشاحن الأجنبي بالمنزل وشراء شاحن 3C بعد الوصول أو استئجار الشواحن المشتركة عبر Alipay أو WeChat في المولات والمحطات.',
    refTableHeading: 'جدول تحويل mAh ↔ Wh الشائع (عند 3.7V)',
    refTableHeaders: ['السعة (mAh)', 'الجهد', 'الطاقة Wh', 'قانون الطيران (CAAC)', 'القطار السريع (NRA)'],
    refFlightRuleLabels: {
      no_approval: '≤100Wh: حقيبة اليد (3C إلزامي داخلياً)',
      airline_approval: '100–160Wh: موافقة الطيران (حد 2)',
      prohibited: '>160Wh: ممنوع نهائياً',
    },
    refHsrRuleLabels: {
      allowed_100wh: '≤100Wh: مسموح بوسم واضح',
      prohibited_over_100wh: '>100Wh: ممنوع في القطار',
    },
    compareTableHeading: 'مقارنة الأمن: الطيران الداخلي (CAAC) مقابل القطار السريع (NRA)',
    compareTableHeaders: ['العنصر / القاعدة', 'الطيران الداخلي (CAAC)', 'القطار السريع (NRA / 12306)'],
    compareTableRows: [
      ['شعار 3C (CCC)', 'شعار 3C واضح إلزامي منذ 2025-06-28؛ CE/FCC/UL غير مقبولة', 'وسم سعة واضح و≤100Wh (لا يُشترط 3C)'],
      ['حد Wh والشحن', '≤100Wh يد؛ 100–160 موافقة (حد 2)؛ >160 ممنوع؛ يُمنع الشحن والاستخدام جواً', '≤100Wh لكل قطعة؛ غير الموسوم ممنوع'],
      ['الولاعات والثقاب', 'ممنوعة تماماً في اليد والأمتعة المسجلة', 'حتى ولاعتين عاديتين؛ التدخين والتدخين الإلكتروني ممنوعان على القطار'],
      ['البخاخات والتجميل', 'مستحضرات التجميل ≤100 مل لسعة العبوة (قطعة لكل نوع)', 'البخاخات المضغوطة ≤150 مل للعبوة (إجمالي ≤600 مل)'],
      ['السكاكين والمقصات', 'ممنوعة داخل المقصورة', 'النصال الأطول من 60 مم ممنوعة في حقيبة اليد'],
      ['المشروبات الكحولية', 'ممنوعة في المقصورة', 'عبوات المصنع المختومة 24%–70% بحد أقصى 3,000 مل؛ >70% ممنوع'],
    ],
    disclaimerHeading: 'تنويه أمني رسمي',
    disclaimerBody:
      'ملخص من لوائح CAAC وNRA العامة. القرار النهائي دائماً لضباط التفتيش الأمني في المطار أو المحطة.',
    sourceLabels: {
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html':
        'توجيه CAAC الطارئ: إلزامية شعار 3C على الرحلات الداخلية (2025-06-26)',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html':
        'حكومة بكين (EN): بدء تطبيق قاعدة 3C في 2025-06-28',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html':
        'حكومة شنغهاي (EN): قواعد 3C و100Wh / 160Wh',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml':
        'إدارة السكك الحديدية الوطنية: قائمة الممنوعات والمقيدات',
    },
    relatedHeading: 'هل تقارن بين الطيران الداخلي والقطار السريع في الصين؟',
    relatedDesc: 'قارن أوقات الرحلة من الباب إلى الباب عبر 35 مساراً أو احسب موعد طرح تذاكر 12306.',
    relatedTrainFlightBtn: 'فتح مقارنة القطار مقابل الطيران',
    relatedRail12306Btn: 'فتح تقويم تذاكر 12306',
    faqs: [
      {
        q: 'هل تكفي علامة CE أو FCC أو UL في الرحلات الداخلية الصينية؟',
        a: 'لا. منذ 28 يونيو 2025 تشترط CAAC وجود شعار 3C (CCC) الصيني الواضح والسليم على جميع الرحلات الداخلية.',
      },
      {
        q: 'هل يمكنني وضع الشاحن غير الحامل لـ 3C في الأمتعة المسجلة؟',
        a: 'لا، يُمنع منعاً باتاً وضع الشواحن المتنقلة أو بطاريات الليثيوم الاحتياطية في الأمتعة المسجلة.',
      },
      {
        q: 'كيف أحول السعة من mAh إلى Wh؟',
        a: 'اضرب mAh في 3.7 فولت ثم اقسم على 1000. مثال: 20,000 mAh تساوي 74Wh.',
      },
      {
        q: 'هل الولاعات مسموحة في الطيران أو القطار بالصين؟',
        a: 'ممنوعة تماماً في الطائرات (حقيبة اليد والشحن)، بينما يسمح القطار السريع بولاعتين عاديتين مع حظر التدخين داخل القطار.',
      },
    ],
  },
};
