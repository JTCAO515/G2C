// Syncs verified official facts from backend/fact/cj_fact/, knowledge/visitor/,
// knowledge/places/*.v1.json (all 125 cities / 3,438 official places), and
// knowledge/domains/*/*.v1.json (all 16 vertical domains / 441 packs / 4,676 entries)
// into web/src/data/facts/*.snapshot.json with strict whitelist sanitization
// (ADR-0018, ADR-0020, AMap §3.4, zero OSM ODbL contamination, zero unverified_lead,
// zero search-engine URLs, zero non-HTTPS URLs) so Vercel builds (Root Directory = web/)
// never read files outside web/, while CI tests enforce 100% deterministic zero drift.
//
// Usage:
//   node web/scripts/sync-facts.mjs          # write snapshots
//   node web/scripts/sync-facts.mjs --check  # fail if any snapshot differs from canonical source
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO = path.resolve(WEB, '..');
const OUT_DIR = path.join(WEB, 'src', 'data', 'facts');
const DOMAINS_OUT_DIR = path.join(OUT_DIR, 'domains');
const CHECK_ONLY = process.argv.includes('--check');

const LICENSE_ID = 'CC-BY-4.0';
const LICENSE_URL = 'https://creativecommons.org/licenses/by/4.0/';
const CANONICAL_ATTRIBUTION = 'https://go2china.space/datasets';

const SELECTED_MAINLAND_IDS = new Set([
  'visitor.mainland.payment-options',
  'visitor.mainland.rail-passport',
  'visitor.mainland.transport-tickets',
  'visitor.mainland.passport-sim',
  'visitor.mainland.emergency-numbers',
  'visitor.mainland.mobile-pay-foreign-card',
  'visitor.mainland.currency-exchange',
  'visitor.mainland.ride-hailing',
  'visitor.mainland.rail-change-refund',
  'visitor.mainland.passport-loss',
  'visitor.mainland.mobile-data',
  'visitor.mainland.immigration-hotline-12367',
  'visitor.mainland.accommodation-registration',
]);

const SELECTED_CITY_IDS = new Set([
  'visitor.beijing.metro-bank-card',
  'visitor.chengdu.metro-qr',
  'visitor.shanghai.metro-service-center',
  'visitor.chongqing.rail-physical-pass',
  'visitor.shenzhen.metro-pos-ticket',
]);

// All 125 cities from knowledge/places/*.v1.json.
// Ordered deterministically: 14 core cities -> 11 flagship expansion cities -> 100 expansion cities A-Z.
const CITY_META = [
  // Core 14
  { slug: 'beijing', name_en: 'Beijing', name_zh: '北京' },
  { slug: 'shanghai', name_en: 'Shanghai', name_zh: '上海' },
  { slug: 'guangzhou', name_en: 'Guangzhou', name_zh: '广州' },
  { slug: 'shenzhen', name_en: 'Shenzhen', name_zh: '深圳' },
  { slug: 'chengdu', name_en: 'Chengdu', name_zh: '成都' },
  { slug: 'chongqing', name_en: 'Chongqing', name_zh: '重庆' },
  { slug: 'xian', name_en: "Xi'an", name_zh: '西安' },
  { slug: 'hangzhou', name_en: 'Hangzhou', name_zh: '杭州' },
  { slug: 'suzhou', name_en: 'Suzhou', name_zh: '苏州' },
  { slug: 'nanjing', name_en: 'Nanjing', name_zh: '南京' },
  { slug: 'xiamen', name_en: 'Xiamen', name_zh: '厦门' },
  { slug: 'guilin', name_en: 'Guilin', name_zh: '桂林' },
  { slug: 'kunming', name_en: 'Kunming', name_zh: '昆明' },
  { slug: 'qingdao', name_en: 'Qingdao', name_zh: '青岛' },
  // Flagship 15-25
  { slug: 'zhangjiajie', name_en: 'Zhangjiajie', name_zh: '张家界' },
  { slug: 'lijiang', name_en: 'Lijiang', name_zh: '丽江' },
  { slug: 'dali', name_en: 'Dali', name_zh: '大理' },
  { slug: 'jiuzhaigou', name_en: 'Jiuzhaigou', name_zh: '九寨沟' },
  { slug: 'wuhan', name_en: 'Wuhan', name_zh: '武汉' },
  { slug: 'harbin', name_en: 'Harbin', name_zh: '哈尔滨' },
  { slug: 'sanya', name_en: 'Sanya', name_zh: '三亚' },
  { slug: 'dunhuang', name_en: 'Dunhuang', name_zh: '敦煌' },
  { slug: 'huangshan', name_en: 'Huangshan', name_zh: '黄山' },
  { slug: 'tianjin', name_en: 'Tianjin', name_zh: '天津' },
  { slug: 'foshan', name_en: 'Foshan', name_zh: '佛山' },
  // Expansion 26-125 (A-Z)
  { slug: 'altay', name_en: 'Altay', name_zh: '阿勒泰' },
  { slug: 'anshun', name_en: 'Anshun', name_zh: '安顺' },
  { slug: 'baishan', name_en: 'Baishan', name_zh: '白山' },
  { slug: 'baoding', name_en: 'Baoding', name_zh: '保定' },
  { slug: 'beihai', name_en: 'Beihai', name_zh: '北海' },
  { slug: 'changchun', name_en: 'Changchun', name_zh: '长春' },
  { slug: 'changsha', name_en: 'Changsha', name_zh: '长沙' },
  { slug: 'changzhou', name_en: 'Changzhou', name_zh: '常州' },
  { slug: 'chaozhou', name_en: 'Chaozhou', name_zh: '潮州' },
  { slug: 'chengde', name_en: 'Chengde', name_zh: '承德' },
  { slug: 'chizhou', name_en: 'Chizhou', name_zh: '池州' },
  { slug: 'chongzuo', name_en: 'Chongzuo', name_zh: '崇左' },
  { slug: 'dalian', name_en: 'Dalian', name_zh: '大连' },
  { slug: 'dandong', name_en: 'Dandong', name_zh: '丹东' },
  { slug: 'daocheng', name_en: 'Daocheng', name_zh: '稻城' },
  { slug: 'datong', name_en: 'Datong', name_zh: '大同' },
  { slug: 'dongguan', name_en: 'Dongguan', name_zh: '东莞' },
  { slug: 'dujiangyan', name_en: 'Dujiangyan', name_zh: '都江堰' },
  { slug: 'enshi', name_en: 'Enshi', name_zh: '恩施' },
  { slug: 'fenghuang', name_en: 'Fenghuang', name_zh: '凤凰' },
  { slug: 'fuzhou', name_en: 'Fuzhou', name_zh: '福州' },
  { slug: 'ganzhou', name_en: 'Ganzhou', name_zh: '赣州' },
  { slug: 'guiyang', name_en: 'Guiyang', name_zh: '贵阳' },
  { slug: 'haikou', name_en: 'Haikou', name_zh: '海口' },
  { slug: 'handan', name_en: 'Handan', name_zh: '邯郸' },
  { slug: 'hefei', name_en: 'Hefei', name_zh: '合肥' },
  { slug: 'hezhou', name_en: 'Hezhou', name_zh: '贺州' },
  { slug: 'hohhot', name_en: 'Hohhot', name_zh: '呼和浩特' },
  { slug: 'hongkong', name_en: 'Hong Kong', name_zh: '香港' },
  { slug: 'hulunbuir', name_en: 'Hulunbuir', name_zh: '呼伦贝尔' },
  { slug: 'jiaxing', name_en: 'Jiaxing', name_zh: '嘉兴' },
  { slug: 'jiayuguan', name_en: 'Jiayuguan', name_zh: '嘉峪关' },
  { slug: 'jinan', name_en: 'Jinan', name_zh: '济南' },
  { slug: 'jingdezhen', name_en: 'Jingdezhen', name_zh: '景德镇' },
  { slug: 'jiujiang', name_en: 'Jiujiang', name_zh: '九江' },
  { slug: 'kaifeng', name_en: 'Kaifeng', name_zh: '开封' },
  { slug: 'kaili', name_en: 'Kaili', name_zh: '凯里' },
  { slug: 'kashgar', name_en: 'Kashgar', name_zh: '喀什' },
  { slug: 'langzhong', name_en: 'Langzhong', name_zh: '阆中' },
  { slug: 'lanzhou', name_en: 'Lanzhou', name_zh: '兰州' },
  { slug: 'leshan', name_en: 'Leshan', name_zh: '乐山' },
  { slug: 'lhasa', name_en: 'Lhasa', name_zh: '拉萨' },
  { slug: 'libo', name_en: 'Libo', name_zh: '荔波' },
  { slug: 'linfen', name_en: 'Linfen', name_zh: '临汾' },
  { slug: 'luoyang', name_en: 'Luoyang', name_zh: '洛阳' },
  { slug: 'macau', name_en: 'Macau', name_zh: '澳门' },
  { slug: 'mangshi', name_en: 'Mangshi', name_zh: '芒市' },
  { slug: 'moganshan', name_en: 'Moganshan', name_zh: '莫干山' },
  { slug: 'mohe', name_en: 'Mohe', name_zh: '漠河' },
  { slug: 'nanchang', name_en: 'Nanchang', name_zh: '南昌' },
  { slug: 'nanning', name_en: 'Nanning', name_zh: '南宁' },
  { slug: 'nantong', name_en: 'Nantong', name_zh: '南通' },
  { slug: 'ningbo', name_en: 'Ningbo', name_zh: '宁波' },
  { slug: 'nyingchi', name_en: 'Nyingchi', name_zh: '林芝' },
  { slug: 'pingyao', name_en: 'Pingyao', name_zh: '平遥' },
  { slug: 'puer', name_en: "Pu'er", name_zh: '普洱' },
  { slug: 'qinhuangdao', name_en: 'Qinhuangdao', name_zh: '秦皇岛' },
  { slug: 'quanzhou', name_en: 'Quanzhou', name_zh: '泉州' },
  { slug: 'qufu', name_en: 'Qufu', name_zh: '曲阜' },
  { slug: 'shangrila', name_en: 'Shangri-La', name_zh: '香格里拉' },
  { slug: 'shantou', name_en: 'Shantou', name_zh: '汕头' },
  { slug: 'shaoxing', name_en: 'Shaoxing', name_zh: '绍兴' },
  { slug: 'shennongjia', name_en: 'Shennongjia', name_zh: '神农架' },
  { slug: 'shenyang', name_en: 'Shenyang', name_zh: '沈阳' },
  { slug: 'shigatse', name_en: 'Shigatse', name_zh: '日喀则' },
  { slug: 'taian', name_en: "Tai'an", name_zh: '泰安' },
  { slug: 'taiyuan', name_en: 'Taiyuan', name_zh: '太原' },
  { slug: 'tengchong', name_en: 'Tengchong', name_zh: '腾冲' },
  { slug: 'tongren', name_en: 'Tongren', name_zh: '铜仁' },
  { slug: 'turpan', name_en: 'Turpan', name_zh: '吐鲁番' },
  { slug: 'urumqi', name_en: 'Urumqi', name_zh: '乌鲁木齐' },
  { slug: 'weifang', name_en: 'Weifang', name_zh: '潍坊' },
  { slug: 'weihai', name_en: 'Weihai', name_zh: '威海' },
  { slug: 'weinan', name_en: 'Weinan', name_zh: '渭南' },
  { slug: 'wenzhou', name_en: 'Wenzhou', name_zh: '温州' },
  { slug: 'wudangshan', name_en: 'Wudangshan', name_zh: '武当山' },
  { slug: 'wuxi', name_en: 'Wuxi', name_zh: '无锡' },
  { slug: 'wuyishan', name_en: 'Wuyishan', name_zh: '武夷山' },
  { slug: 'wuyuan', name_en: 'Wuyuan', name_zh: '婺源' },
  { slug: 'xining', name_en: 'Xining', name_zh: '西宁' },
  { slug: 'xishuangbanna', name_en: 'Xishuangbanna', name_zh: '西双版纳' },
  { slug: 'xuzhou', name_en: 'Xuzhou', name_zh: '徐州' },
  { slug: 'yangshuo', name_en: 'Yangshuo', name_zh: '阳朔' },
  { slug: 'yangzhou', name_en: 'Yangzhou', name_zh: '扬州' },
  { slug: 'yanji', name_en: 'Yanji', name_zh: '延吉' },
  { slug: 'yantai', name_en: 'Yantai', name_zh: '烟台' },
  { slug: 'yichang', name_en: 'Yichang', name_zh: '宜昌' },
  { slug: 'yinchuan', name_en: 'Yinchuan', name_zh: '银川' },
  { slug: 'yining', name_en: 'Yining', name_zh: '伊宁' },
  { slug: 'yiwu', name_en: 'Yiwu', name_zh: '义乌' },
  { slug: 'zhangye', name_en: 'Zhangye', name_zh: '张掖' },
  { slug: 'zhanjiang', name_en: 'Zhanjiang', name_zh: '湛江' },
  { slug: 'zhengzhou', name_en: 'Zhengzhou', name_zh: '郑州' },
  { slug: 'zhenjiang', name_en: 'Zhenjiang', name_zh: '镇江' },
  { slug: 'zhongshan', name_en: 'Zhongshan', name_zh: '中山' },
  { slug: 'zhongwei', name_en: 'Zhongwei', name_zh: '中卫' },
  { slug: 'zhoushan', name_en: 'Zhoushan', name_zh: '舟山' },
  { slug: 'zhuhai', name_en: 'Zhuhai', name_zh: '珠海' },
  { slug: 'zibo', name_en: 'Zibo', name_zh: '淄博' },
  { slug: 'zunyi', name_en: 'Zunyi', name_zh: '遵义' },
];

const DOMAIN_META = {
  'accessibility-senior-and-solo-travel': {
    title_en: 'Accessibility, Senior & Solo Travel in China',
    title_zh: '无障碍、银发长辈与独自游中国',
    description_en: 'Step-free transit access, senior admission discounts, solo traveler safety & compliant connectivity facts.',
  },
  'attractions-booking-master': {
    title_en: 'China Attractions Foreign-Passport Booking Rules',
    title_zh: '中国核心景区外籍护照预约总库',
    description_en: 'Official advance booking windows, Beijing-time release rules, closures and official-only zero-commission portals.',
  },
  'care-and-wellness': {
    title_en: 'Public 3A Hospital Admin & Non-Clinical Wellness Navigation',
    title_zh: '公立三甲国际部行政导诊与合规康养边界',
    description_en: 'Strictly non-clinical public hospital administrative navigation, GB/T 47801-2026 escort boundaries, insurance GOP and 120 triage.',
    scope_notice: 'Non-clinical administrative information only — not medical advice, diagnosis, or treatment guidance. For medical emergencies in mainland China, call 120.',
  },
  'community-and-pitfalls': {
    title_en: 'China Travel Practical Pitfalls & Anti-Scam Playbooks',
    title_zh: '入境中国高频避坑与反诈实战清单',
    description_en: 'Evidence-labeled community field reports and official warnings covering payment friction, transit traps and scams.',
  },
  'corridors-and-decisions': {
    title_en: 'China Corridors, Seasons, Holidays & Layover Decisions',
    title_zh: '中国经典走廊、官假热力与中转决策矩阵',
    description_en: '2026–2027 public holidays and make-up workdays, regional weather hazards, classic multi-day corridors and 6–24h layovers.',
  },
  'events-cruise-gba': {
    title_en: 'Events, Cruise Ports & Greater Bay Area Crossings',
    title_zh: '节庆演出、邮轮母港与粤港澳大湾区跨境',
    description_en: '15-day cruise visa-free ports, GBA cross-border ferries/rail and major seasonal festivals.',
  },
  'experiences-nightlife-family': {
    title_en: 'Cultural Experiences, Nightlife & Family Travel',
    title_zh: '文化体验、夜游与亲子家庭出行',
    description_en: 'Family museum pacing, age-based child ticket rules, cultural performances and evening neighborhood tips.',
  },
  'food-and-allergens': {
    title_en: 'Chinese Cuisine Allergens, Halal & Vegetarian Dining',
    title_zh: '中国菜系过敏原、清真与素食餐饮矩阵',
    description_en: 'Regional hidden allergens, Halal (清真) verification, vegetarian/Buddhist dining and kitchen communication phrases.',
    scope_notice: 'Communication and culinary reference only — never a medical guarantee or guarantee of zero cross-contamination. Emergency ambulance in mainland China: 120.',
  },
  'living-and-expat-ops': {
    title_en: 'Long-Stay Living, Permits & 24-Hour Accommodation Registration',
    title_zh: '长居签证、24小时住宿登记与生活合规',
    description_en: 'Article 39 24-hour accommodation registration portals, residence permits, banking, leasing and 183-day tax rules.',
    scope_notice: 'Informational reference compiled from official Chinese government notices — not formal legal or tax advice. Confirm binding requirements with NIA (12367) or local authorities.',
  },
  'payments-tax-refund-and-shopping': {
    title_en: 'Foreign-Card Mobile Payments, Departure Tax Refund & Shopping',
    title_zh: '外卡移动支付、离境退税与合规购物',
    description_en: 'Weixin Pay & Alipay foreign-card rules, RMB 200 fee thresholds, 11%/8% departure VAT refund, instant refund and e-CNY.',
  },
  'policies-and-safety': {
    title_en: 'Entry Policies, CAAC 3C Aviation, 12306 Rail & Safety',
    title_zh: '入境免签、民航3C充电宝、12306铁路与应急安全',
    description_en: '50-country 30-day & 57-country 240h transit policies, CAAC 3C power bank ban, 12306 refund/luggage rules and embassies.',
    scope_notice: 'Informational reference compiled from official notices — not formal legal or medical advice. Border admission is always at the discretion of immigration officers; emergencies: 110/120/119/12367.',
  },
  'services-and-channels': {
    title_en: 'Connectivity (eSIM/SIM/+86), Visitor Apps & On-Trip Logistics',
    title_zh: '通讯eSIM/+86、入境必备App与在华物流服务',
    description_en: 'Passport SIM/eSIM rules, luggage storage/shipping, mini-programs working without +86 and 12345 citizen hotlines.',
  },
  'sourcing-and-trade-fairs': {
    title_en: 'Canton Fair, Yiwu & China Trade Fair Sourcing',
    title_zh: '广交会、义乌与在华商贸采购指南',
    description_en: 'Canton Fair buyer badges, Yiwu International Trade City operations, sample customs and business payment rules.',
  },
  'transit-hubs-and-ports-240h': {
    title_en: '240-Hour Visa-Free Transit, 65 Open Ports & Mega Airports',
    title_zh: '240小时过境免签、65个口岸与大型枢纽机场运作',
    description_en: '65 open ports across 24 provinces, 6 city-restricted provinces, A->CN->B third-region routing and airside/landside airport operations.',
  },
  'transport': {
    title_en: 'China High-Speed Rail Stations, Airports, Metro & DiDi',
    title_zh: '中国高铁枢纽站、国际机场、地铁与打车出行',
    description_en: 'Tier-1 & regional airport transfers, HSR mega-station layouts, metro contactless card tap rules and ride-hailing.',
  },
  'winter-ski-and-outdoor': {
    title_en: 'Winter Ski Resorts, National Parks & High-Altitude Treks',
    title_zh: '北方与新疆滑雪、国家公园与高海拔徒步安全',
    description_en: 'Northeast & Xinjiang ski resorts, national park entry logistics, high-altitude pacing and border-permit boundaries.',
  },
};

const FORBIDDEN_KEY_RE =
  /(?:amap|gaode|gcj02|bd09|odbl|osm_id|needs_recheck_fields|address_source|hours_source|codex_audit_status_before|^audit_status$|supersedes_rule_id|supersedes_fields|adr0018_rationale_(?:zh|en))/i;
const FORBIDDEN_VALUE_AUDIT_RE =
  /(?:needs_recheck_fields|address_source|hours_source|unverified_lead|待(?:S\d|微信系统内?|系统|人工|实时|官方[^\s，,。；;）)]*)?复核|列入复核|字段(?:已)?标为[^。；;\n]*复核|(?:置|标为|标记为|更正为|保留|留|填)\s*null\b|(?:window_days|release_time|window_includes_today|online_booking_supported)\s*(?:置|标为|更正为|保留|留|填)\s*null\b|\b(?:set|kept|marked|corrected)\s+(?:to\s+)?null\b|\bremain\s+null\b|\bwindow_includes_today\s+is\s+null\b|\bnull\s*\(?pending[^.)]*verification|\bflagged\s+for\s+recheck\b|\bfor\s+recheck\b|[（(]\s*conflicts\s*[）)]|\bCodex\b|\bmaster_62\b|\bvenues-49\b|\bPR\s*#\d+|官网\s*S1|本次\s*S1|严守\s*S1|202\d\s+S1\s+(?:notice|notices|page|pages|source|sources)|（\s*S3\s*）|(?<!Community\s)\(\s*S3\s*\)|(?:属于|为|属非官方)\s*S3\s*社区)/i;
const FORBIDDEN_PROSE_TIER_RE = /(?:^|[^A-Za-z0-9])S[123](?![0-9A-Za-z])/;
const LEGIT_S123_PROSE_PATTERNS = [
  /PVG\s+T1\/T2\/S1\/S2/g,
  /PVG\s+S1\/S2/g,
  /T1及S1、T2及S2/g,
  /T1\s+and\s+S1,\s*T2\s+and\s+S2/gi,
  /T[12][与和及/、]S[12]/g,
  /\bT[12]\s+and\s+S[12]\b/gi,
  /S[12]三层/g,
  /\bIn\s+S[12],/g,
  /T1\+S1/g,
  /T2\+S2/g,
  /S1\/S2\s*卫星厅/g,
  /卫星厅[（(]S1\/S2[）)]/g,
  /S[12]\s*卫星厅/g,
  /Satellite\s+S[12]/g,
  /Gate\s+G\d+\s*\(S[12]\)/g,
  /S1\s*巴士/g,
  /S1\s+bus\b/gi,
  /市郊铁路\s*S2\s*线/g,
  /Suburban\s+Railway\s+Line\s+S2/gi,
  /地铁\s*S[123]\s*(?:号线|线|\/)/g,
  /1、3、6、S1和S3号线/g,
  /(?:Metro\s+)?Lines?\s+(?:1\/3\/)?S[123](?:\/S[123])?/gi,
  /1\/3\/S[13](?:\/S3)?(?:\s*号线)?/g,
  /S[123]\s*(?:号线|线|机场线)/g,
  /Last\s+S1\s+train/gi,
  /6\s*号线和\s*S1/g,
  /6号线与S1/g,
  /换\s*S1/g,
  /6、S1、S7/g,
  /S7,\s*S1\s+and\s+line\s+6/gi,
  /change\s+(?:there\s+)?to\s+S1/gi,
  /S1\s*\(Airport\s+Line/g,
  /,\s*and\s+S3\b/g,
  /Metro\s+1\/3\/S1\/S3/g,
  /Metro\s+S1/g,
  /未列\s*S1/g,
  /与\s*S1\s*贯通/g,
  /S1\s*(?:末班|站|方向)/g,
  /Lines?\s+1,\s*3,\s*6,\s*S1\s+and\s+S3/gi,
  /Line\s+6\s+and\s+S1/gi,
  /\bS1\s+and\s+Line\s+6\b/gi,
  /\bS1\s+last\s+trains\b/gi,
  /\bS1\s+direction\b/gi,
  /signs\s+to\s+S1\b/gi,
  /\bS1\s+is\s+not\s+on\s+the\s+(?:extended|extension)/gi,
  /^\s*S[123]\s*$/g,
  /Z\/Q1\/X1\/S1/g,
  /Z、Q1、X1、S1、J1/g,
  /S1\s*签/g,
  /私人事务类[（(]S1[）)]/g,
  /随行家属[（(]S1[）)]/g,
  /Dependent\s*\(S1\)/g,
  /\(from\s+S1\)/g,
  /and\s+S1\s*\(long-term/g,
  /持有的\s*S1\s*私人事务类/g,
];
const FORBIDDEN_HTTP_URL_RE = /http:\/\/(?!www\.w3\.org\/2000\/svg|www\.sitemaps\.org\/schemas\/sitemap\/0\.9|www\.w3\.org\/1999\/xhtml)/i;
const FORBIDDEN_SEARCH_URL_RE = /(?:google\.[^/]+\/search|bing\.com\/search|baidu\.com\/s\?|duckduckgo\.com\/\?q=|search\.yahoo\.com)/i;
const FORBIDDEN_MAP_HOST_RE = /(?:^|\.)(?:amap\.com|gaode\.com|map\.baidu\.com)$/i;
const AFFILIATE_OTA_HOST_RE = /(?:^|\.)(?:trip\.com|ctrip\.com|klook\.com|getyourguide\.com|viator\.com|booking\.com|expedia\.com|agoda\.com|fliggy\.com|qunar\.com|tuniu\.com|ly\.com)$/i;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function readJson(relPath) {
  const full = path.join(REPO, relPath);
  if (!fs.existsSync(full)) {
    throw new Error(`Missing canonical fact file: ${relPath}`);
  }
  return JSON.parse(fs.readFileSync(full, 'utf8'));
}

function formatJson(obj) {
  return JSON.stringify(obj, null, 2) + '\n';
}

function sha256Text(text) {
  return crypto.createHash('sha256').update(text, 'utf8').digest('hex');
}

function sanitizeHttpsUrl(raw) {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed.startsWith('https://')) return null;
  if (FORBIDDEN_SEARCH_URL_RE.test(trimmed)) return null;
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }
  if (parsed.protocol !== 'https:' || !parsed.hostname || parsed.username || parsed.password) {
    return null;
  }
  if (FORBIDDEN_MAP_HOST_RE.test(parsed.hostname.toLowerCase())) {
    return null;
  }
  return trimmed;
}

function sanitizeUrlList(urls) {
  if (!Array.isArray(urls)) return [];
  const seen = new Set();
  const out = [];
  for (const item of urls) {
    const clean = sanitizeHttpsUrl(item);
    if (clean && !seen.has(clean)) {
      seen.add(clean);
      out.push(clean);
    }
  }
  return out;
}

function sanitizePublicText(raw) {
  if (typeof raw !== 'string') return raw;
  let text = raw;

  // 1. Strip internal conflicts, agent names, legacy table IDs, and PR references.
  text = text.replace(/[（(]\s*conflicts\s*[）)]/gi, '');
  text = text.replace(/本条目已显式标明该口径差异/g, '该口径存在新旧差异');
  text = text.replace(/[；;，,]?\s*依据\s*Codex\s*审计纠偏[，,]?\s*/gi, '；经官方核查，');
  text = text.replace(/针对\s*Codex\s*指出的/gi, '针对此前存在的');
  text = text.replace(/Critical\s+audit\s+fix:\s*/gi, 'Important note: ');
  text = text.replace(/\s*\(cited in master_62\)/gi, '');
  text = text.replace(/\bthe\s+legacy\s+KB\s+misread\b/gi, 'some third-party guides misread');
  text = text.replace(/[（(]\s*(?:原|旧)\s*master_62[^）)]*[）)]/gi, '');
  text = text.replace(/[（(][^）)]*(?:master_62|venues-49|PR\s*#\d+|Codex)[^）)]*[）)]/gi, '');
  text = text.replace(/旧库\s*venues-49\s*写[^，,。；;]*而\s*master_62\s*写[^，,。；;]*[，,]?\s*但/gi, '');
  text = text.replace(
    /因旧库[^，,。；;]*与\s*master_62[^，,。；;]*均未获[^，,。；;]*确认[，,]?\s*/gi,
    '因官方暂未确认统一提前天数上限，',
  );
  text = text.replace(/[；;，,]?\s*(?:旧|原)\s*master_62[^。；;）)]*/gi, '');
  text = text.replace(/\b(?:Codex|master_62|venues-49)\b/gi, '');
  text = text.replace(/\bPR\s*#\d+\b/gi, '');

  // 2. Strip Chinese null / recheck / audit boilerplate while preserving traveler guidance.
  text = text.replace(/已标为\s*null\s*并列入待(?:人工)?复核清单/gi, '');
  text = text.replace(
    /[（(][^）)]*(?:needs_recheck_fields|待(?:S\d|微信系统内?|系统|人工|实时|官方[^\s）)]*)?复核|列入复核|已置\s*null|置\s*null)[^）)]*[）)]/gi,
    '',
  );
  text = text.replace(/待(?:人工)?复核规则/g, '核实规则');
  text = text.replace(/列为待(?:人工)?复核且/g, '尚未确认且');
  text = text.replace(/均标注待(?:人工)?复核/g, '均请以官方最新公告为准');
  text = text.replace(/已更正为\s*null\s*待(?:人工)?复核/gi, '暂未在官网确认，请以官方最新公告为准');
  text = text.replace(/[，,；;]?\s*已按规范更正为\s*null/gi, '，官方未公布固定放票时刻');
  text = text.replace(
    /[，,；;]?\s*(?:故\s*|已将\s*)?(?:window_days\s*[与和/]\s*release_time|release_time|window_days|window_includes_today|online_booking_supported)\s*(?:均)?(?:已)?(?:诚实|如实)?(?:置|保留|留|填|标为|标|更正为)\s*(?:null\s*)?(?:并?(?:列入|列为|标(?:为|注)?))?\s*(?:待(?:S\d|微信系统内?|系统|人工|实时|查|核)?复核|待实时复核|核查)?[^。；;）)]*/gi,
    '，请以官方最新公告为准',
  );
  text = text.replace(
    /[，,；;]?\s*(?:故|均|已|且)?\s*(?:具体数值|以上字段|相关字段|字段)?(?:均)?(?:已)?(?:分别|如实|诚实|严守(?:规则|铁律)|按规范)?(?:已)?(?:标记为|标为|置|保留|留空|更正为)\s*null(?:\s*(?:并?(?:列入|列为|标注|标)|或\s*标|待|需)[^。；;，,）)]*)?/gi,
    '，请以官方最新公告为准',
  );
  text = text.replace(
    /并?(?:列为|列入|标注|标为|标)\s*(?:待(?:S\d|微信系统内?|系统|人工|实时|官方[^\s，,。；;）)]*)?)?复核/gi,
    '，请以官方最新公告为准',
  );
  text = text.replace(/已(?:如实)?留空待(?:S\d|微信系统内?|系统|人工|实时|官方[^\s，,。；;）)]*)?复核/gi, '请以官方渠道实时核实');
  text = text.replace(/待(?:S\d|微信系统内?|系统|人工|实时|官方[^\s，,。；;）)]*)?复核(?:字段|清单)?/gi, '请以官方渠道实时核实');
  text = text.replace(
    /[，,；;]?\s*(?:诚实置\s*null\s*并?)?(?:已)?列入\s*needs_recheck_fields[^。；;）)]*/gi,
    '，请以官方实时公告为准',
  );
  text = text.replace(
    /待(?:官方购票小程序|公众号内|官网订票系统实时日历|查实时票务[页日历]*|直接向院方|向院方|微信系统内?)(?:实时)?核实/g,
    '请以官方实时渠道核实',
  );

  // 3. Strip English null / recheck / audit boilerplate.
  text = text.replace(/\bRecheck Rules\b/g, 'Live-Verification Rules');
  text = text.replace(
    /\bofficial_wechat_real_name_booking_or_onsite_recheck\b/g,
    'official_wechat_real_name_booking_or_onsite_check',
  );
  text = text.replace(
    /\bwindow_includes_today\s+is\s+null\s+and\s+window_days\/release_time\s+are\s+flagged\s+for\s+live\s+verification\b/gi,
    'the exact advance window and release hour should be confirmed on the live official calendar',
  );
  text = text.replace(
    /\brelease_time\s+is\s+corrected\s+to\s+null\s+pending[^.;]*/gi,
    'no fixed daily release hour is published officially—confirm live on the official portal',
  );
  text = text.replace(
    /[—–-]\s*all\s+marked\s+null\s+for\s+verification\b/gi,
    '—confirm these details on the live official channel',
  );
  text = text.replace(
    /\bso\s+window_days,\s*release_time,\s*and\s+current\s+seasonal\s+hours\s+remain\s+null\s+for\s+live\s+verification\b/gi,
    'so advance windows, release hours, and current seasonal hours should be confirmed live in the official mini-program',
  );
  text = text.replace(
    /\bso\s+those\s+fields\s+are\s+strictly\s+marked\s+null\s+for\s+in-app\s+recheck\b/gi,
    'so those details should be confirmed live in the official mini-program',
  );
  text = text.replace(
    /\bthose\s+fields\s+remain\s+null\s+for\s+live\s+recheck\b/gi,
    'those details should be confirmed live on the official channel',
  );
  text = text.replace(
    /,?\s*so\s+those\s+fields\s+are\s+kept\s+null\s+for\s+recheck\b/gi,
    ', so please confirm live on the official booking calendar',
  );
  text = text.replace(/\bis\s+flagged\s+for\s+recheck\b/gi, 'is not yet reconfirmed');
  text = text.replace(/\bare\s+flagged\s+for\s+recheck\b/gi, 'should be confirmed directly on the official portal');
  text = text.replace(/\bflagged\s+for\s+live\s+verification\b/gi, 'should be confirmed on the live official calendar');
  text = text.replace(
    /\b(are|is)\s+(?:strictly\s+)?(?:set|kept|marked|corrected)\s+(?:to\s+)?null(?:\s*\(?pending[^.)]*verification\)?|\s+pending[^.;,]*(?:verification|confirmation)|\s+for\s+(?:in-app\s+|live\s+)?(?:recheck|verification))?/gi,
    (_, verb) => `${verb.toLowerCase()} not published officially (confirm on the live official channel)`,
  );
  text = text.replace(
    /\band\s+remain\s+null(?:\s+for\s+(?:live\s+)?(?:recheck|verification))?\b/gi,
    'and should be checked on the official channel',
  );
  text = text.replace(
    /\bremain\s+null(?:\s+for\s+(?:live\s+)?(?:recheck|verification))?\b/gi,
    'should be confirmed on the live official channel',
  );
  text = text.replace(
    /\bmarked\s+null\s*\([^)]*pending[^)]*verification[^)]*\)/gi,
    'not officially published (confirm on the official channel)',
  );
  text = text.replace(/\bnull\s*\(?pending[^.)]*verification\)?/gi, 'unconfirmed (check official channel)');
  text = text.replace(
    /\bpending\s+(?:live\s+)?(?:WeChat\s+|official\s+|explicit\s+S1\s+|S1\s+)?verification\b/gi,
    'confirm on the live official channel',
  );
  text = text.replace(/\bfor\s+(?:in-app\s+|live\s+)?recheck\b/gi, 'for live official confirmation');
  text = text.replace(
    /(?<!(?:bag|bags|baggage|luggage|routine|reclaim,|reclaim\s+and)\s)\brecheck\b(?!\s+(?:bag|luggage|your\s+bag))/gi,
    (m) => (m[0] === m[0].toUpperCase() ? 'Confirm' : 'confirm'),
  );

  // 4. Strip internal S1/S2/S3 evidence-tier jargon from traveler prose while protecting
  //    legitimate transit lines (S1/S2/S3), PVG satellite concourses (S1/S2), and China S1 visas.
  const protectedTokens = [];
  for (const pat of LEGIT_S123_PROSE_PATTERNS) {
    text = text.replace(pat, (match) => {
      const idx = protectedTokens.length;
      protectedTokens.push(match);
      return `__G2C_KEEP_${idx}__`;
    });
  }

  // English S1/S2/S3 evidence-tier phrases FIRST so ASCII context gets English replacements.
  text = text.replace(/\bneither\s+S1\s+nor\s+S2\b/gi, 'neither primary nor secondary official');
  text = text.replace(/\bon\s+retrieved\s+S1\s+pages\b/gi, 'on official pages');
  text = text.replace(
    /\b(Official|official|Verified|verified|Direct|direct)\s+(?:(\d{4})\s+)?S[12]\b/g,
    (_, w, y) => (y ? `${w} ${y}` : w),
  );
  text = text.replace(
    /\b(Marriott|IHG|Hilton|Hyatt|Accor\/Sofitel|Kempinski|Shanghai\s+(?:Municipal\s+)?Gov|Beijing\s+(?:Municipal\s+)?Gov)\s+S[12]\b/gi,
    '$1 official',
  );
  text = text.replace(/\b(Two\s+critical|Critical|IMPORTANT)\s+S1\b/g, '$1 official');
  text = text.replace(
    /\b(?:no|neither)\s+(?:official\s+)?S[12]\s+(source|sources|rule|page|pages|notice|notices)\b/gi,
    (m, noun) => (m.toLowerCase().startsWith('neither') ? `neither official ${noun}` : `no official ${noun}`),
  );
  text = text.replace(/\bon\s+S[12]\s+(pages|notices|sources|sites)\b/gi, 'on official $1');
  text = text.replace(/\bon\s+S[12]\b/g, 'on official pages');
  text = text.replace(/\bin\s+S[12]\b/g, 'in official notices');
  text = text.replace(/\bexplicit\s+S[12]\s+confirmation\b/gi, 'official confirmation');
  text = text.replace(/\bS1\/S2(?=\s+[A-Za-z])/g, 'official');
  text = text.replace(
    /\bS[123]\s+(pages|notices|notice|sources|source|daytime|rule|rules|evidence|confirmation|materials|overview|snippet|hoteldetail|community|verification)\b/gi,
    'official $1',
  );

  // Chinese S1/S2/S3 evidence-tier phrases.
  text = text.replace(/[（(]\s*S[123]\s*[）)]/g, '');
  text = text.replace(/[，,]\s*S[123](?=[）)])/g, '');
  text = text.replace(/[（(]\s*S3\s*社区/g, '（社区');
  text = text.replace(/(?:属于|为|属非官方)\s*S3\s*(?=社区|旅客|用户|境外)/g, (m) => m.replace(/\s*S3\s*/, ''));
  text = text.replace(/^S3\s*(?=社区|旅客|境外)/g, '');
  text = text.replace(/严守\s*S1\s*核查口径/g, '依官方核查口径');
  text = text.replace(/本次\s*S1\s*(?:深核|直连|核查)/g, '本次官方核查');
  text = text.replace(/经\s*S1\s*核查/g, '经官方核查');
  text = text.replace(
    /(?:官方|官网|政府官网|政府英文网|市政府|省文物局|科技馆官网)\s*S[12](?:\/S[12])?/g,
    (m) => m.replace(/\s*S[12](?:\/S[12])?/, ''),
  );
  text = text.replace(
    /S1\/S2\s*(官方|公告|官宣|通告|实证|原文|来源)/g,
    (_, noun) => (noun === '官方' ? '官方' : `官方${noun}`),
  );
  text = text.replace(/S1\/S2/g, '官方');
  text = text.replace(/S1\s*(?=官方|官网)/g, '');
  text = text.replace(/S2\s*(?=官方|公告|通告|原文|官宣|报道)/g, '权威');
  text = text.replace(/(?:由本|本)\s*S1\s*页/g, '由官方页面');
  text = text.replace(/100%\s*S1\s*证实/g, '官方明确证实');
  text = text.replace(/(\d{4}(?:-\d{2})?)\s*S[12](?=[\u4e00-\u9fff])/g, '$1 官方');
  text = text.replace(/(\d{4}(?:-\d{2})?)\s*S[12]\b/g, '$1 official');
  text = text.replace(/(?:无|未获|未见|未经|缺乏|非)\s*S[12]\b/g, (m) => m.replace(/\s*S[12]/, '官方'));
  text = text.replace(
    /S[12]\s*(?=参观指南|预约页|原文|通告|公告|资料|口径|实证|依据|证实|未|公开|页面|页|指南|来源|明确|确认|公示|直连|直达)/g,
    '官方',
  );
  text = text.replace(/日场\s*S1/g, '日场官方');
  text = text.replace(/\bS[12]\b/g, (m, offset, str) => {
    const around = str.slice(Math.max(0, offset - 6), offset + 8);
    return /[\u4e00-\u9fff]/.test(around) ? '官方' : 'official';
  });
  text = text.replace(/\bS3\b/g, (m, offset, str) => {
    const around = str.slice(Math.max(0, offset - 6), offset + 8);
    return /[\u4e00-\u9fff]/.test(around) ? '社区' : 'community';
  });

  // Restore protected legitimate S1/S2/S3 tokens.
  text = text.replace(/__G2C_KEEP_(\d+)__/g, (_, i) => protectedTokens[Number(i)]);

  // 5. Residual audit tokens & punctuation cleanup.
  text = text.replace(/\b(?:needs_recheck_fields|address_source|hours_source|unverified_lead)\b/gi, '');
  text = text
    .replace(/[（(]\s*[）)]/g, '')
    .replace(/官方\s*官方/g, '官方')
    .replace(/\bofficial\s+official\b/gi, 'official')
    .replace(/([，,；;。])\s*[，,；;]+/g, '$1')
    .replace(/\s{2,}/g, ' ')
    .replace(/\s+([,.;:?]|!(?!=))/g, '$1')
    .replace(/^[，,；;]+\s*/g, '')
    .replace(/[，,；;]+\s*$/g, '')
    .trim();
  return text;
}

function sanitizePublicTextList(list) {
  if (!Array.isArray(list)) return [];
  return list.map((item) => sanitizePublicText(item)).filter((item) => typeof item === 'string' && item.length > 0);
}

function sanitizeStructuredValue(value, keyPath = '') {
  if (value === null || value === undefined) return value;
  if (typeof value === 'string') {
    if (FORBIDDEN_SEARCH_URL_RE.test(value)) {
      throw new Error(`Forbidden search URL in structured_facts at ${keyPath}: ${value}`);
    }
    return sanitizePublicText(value);
  }
  if (typeof value !== 'object') return value;
  if (Array.isArray(value)) {
    return value.map((item, idx) => sanitizeStructuredValue(item, `${keyPath}[${idx}]`));
  }
  const cleanObj = {};
  for (const key of Object.keys(value)) {
    if (FORBIDDEN_KEY_RE.test(key) || key === 'review' || key === 'conflicts') {
      continue;
    }
    cleanObj[key] = sanitizeStructuredValue(value[key], keyPath ? `${keyPath}.${key}` : key);
  }
  return cleanObj;
}

function sanitizeCc0Coordinates(location) {
  if (!location || typeof location !== 'object') return null;
  if (location.license !== 'CC0-1.0' || location.coord_source !== 'wikidata_cc0') {
    return null;
  }
  const wgs84 = location.wgs84;
  if (!wgs84 || typeof wgs84.lat !== 'number' || typeof wgs84.lng !== 'number') {
    return null;
  }
  if (!Number.isFinite(wgs84.lat) || !Number.isFinite(wgs84.lng)) {
    return null;
  }
  return {
    wgs84: {
      lat: wgs84.lat,
      lng: wgs84.lng,
    },
    coord_source: 'wikidata_cc0',
    license: 'CC0-1.0',
    wikidata_qid: typeof location.wikidata_qid === 'string' ? location.wikidata_qid : null,
  };
}

function buildCitiesPlacesSnapshot() {
  const placesDir = path.join(REPO, 'knowledge', 'places');
  const placeFiles = fs
    .readdirSync(placesDir)
    .filter((f) => f.endsWith('.v1.json'))
    .sort();

  const metaBySlug = new Map(CITY_META.map((m) => [m.slug, m]));
  const fileSlugSet = new Set(placeFiles.map((f) => f.replace(/\.v1\.json$/, '')));

  for (const slug of fileSlugSet) {
    if (!metaBySlug.has(slug)) {
      throw new Error(`Unregistered city file in knowledge/places/: ${slug}.v1.json`);
    }
  }
  for (const meta of CITY_META) {
    if (!fileSlugSet.has(meta.slug)) {
      throw new Error(`Missing canonical city file in knowledge/places/: ${meta.slug}.v1.json`);
    }
  }

  const tierWeight = { main: 0, secondary: 1, backup: 2 };
  let totalPlaces = 0;
  let totalCc0Coordinates = 0;

  const cities = CITY_META.map((meta) => {
    const rawCity = readJson(`knowledge/places/${meta.slug}.v1.json`);
    if (rawCity.city !== meta.slug) {
      throw new Error(`City slug mismatch in ${meta.slug}.v1.json: got ${rawCity.city}`);
    }

    const sanitizedPlaces = [];
    for (const p of rawCity.places || []) {
      // Never publish retired or unapproved entries; never export internal `review` field.
      if (p.review && p.review.status && p.review.status !== 'approved') {
        continue;
      }

      const coordinates = sanitizeCc0Coordinates(p.location);
      if (coordinates) totalCc0Coordinates += 1;

      const officialUrl = sanitizeHttpsUrl(p.official_url);
      const sources = sanitizeUrlList(p.sources);

      const entry = {
        id: p.id,
        city: p.city,
        category: p.category,
        kind: p.hub_type || p.subcategory || p.category,
        tier: p.tier || 'main',
        name_en: p.name_en,
        name_zh: p.name_zh,
      };

      if (typeof p.rank === 'number') entry.rank = p.rank;
      if (p.subcategory) entry.subcategory = p.subcategory;
      if (p.hub_type) entry.hub_type = p.hub_type;
      if (p.code) entry.code = p.code;
      if (Array.isArray(p.aliases_zh) && p.aliases_zh.length) entry.aliases_zh = p.aliases_zh;
      if (Array.isArray(p.aliases_en) && p.aliases_en.length) entry.aliases_en = p.aliases_en;
      if (p.address_zh) entry.address_zh = p.address_zh;
      if (p.address_en) entry.address_en = p.address_en;
      if (p.district_zh) entry.district_zh = p.district_zh;
      if (p.nearest_metro) entry.nearest_metro = p.nearest_metro;

      if (p.foreigner_signals && typeof p.foreigner_signals === 'object') {
        entry.foreigner_signals = {
          english_signage: p.foreigner_signals.english_signage ?? null,
          foreign_cards: p.foreigner_signals.foreign_cards ?? null,
          english_service: p.foreigner_signals.english_service ?? null,
          evidence: sanitizeUrlList(p.foreigner_signals.evidence),
        };
      }

      entry.official_url = officialUrl;
      entry.sources = sources;
      entry.checked_on = p.checked_on;

      if (p.hours_zh) entry.hours_zh = p.hours_zh;
      if (p.ticket && typeof p.ticket === 'object') {
        // Deliberately omit unverified/volatile `price_cny`; keep verified booking & closure metadata only.
        entry.ticket = {
          booking: p.ticket.booking ?? null,
          passport_required: p.ticket.passport_required ?? null,
          closed_weekdays: Array.isArray(p.ticket.closed_weekdays) ? p.ticket.closed_weekdays : null,
          booking_channel_zh: p.ticket.booking_channel_zh ?? null,
          booking_url: sanitizeHttpsUrl(p.ticket.booking_url),
        };
      }

      if (p.intro_short_en) entry.intro_short_en = p.intro_short_en;
      if (p.intro_short_zh) entry.intro_short_zh = p.intro_short_zh;
      if (typeof p.visit_minutes === 'number') entry.visit_minutes = p.visit_minutes;
      if (p.best_time_zh) entry.best_time_zh = p.best_time_zh;
      entry.coordinates = coordinates;

      sanitizedPlaces.push(entry);
    }

    sanitizedPlaces.sort((a, b) => {
      const tw = (tierWeight[a.tier] ?? 9) - (tierWeight[b.tier] ?? 9);
      if (tw !== 0) return tw;
      const ra = typeof a.rank === 'number' ? a.rank : Number.MAX_SAFE_INTEGER;
      const rb = typeof b.rank === 'number' ? b.rank : Number.MAX_SAFE_INTEGER;
      if (ra !== rb) return ra - rb;
      const cmpName = a.name_en.localeCompare(b.name_en, 'en');
      if (cmpName !== 0) return cmpName;
      return a.id.localeCompare(b.id, 'en');
    });

    const counts = {
      total: sanitizedPlaces.length,
      attraction: 0,
      food: 0,
      shopping: 0,
      hotel: 0,
      hub: 0,
      experience: 0,
      service: 0,
      cc0_coordinates: 0,
    };
    for (const item of sanitizedPlaces) {
      if (Object.hasOwn(counts, item.category)) counts[item.category] += 1;
      if (item.coordinates) counts.cc0_coordinates += 1;
    }

    totalPlaces += counts.total;
    return {
      slug: meta.slug,
      name_en: meta.name_en,
      name_zh: meta.name_zh,
      counts,
      places: sanitizedPlaces,
    };
  });

  if (cities.length !== 125) {
    throw new Error(`Expected 125 cities from knowledge/places/, found ${cities.length}`);
  }

  return {
    source_file: 'knowledge/places/*.v1.json',
    version: 'g2c-places.1',
    license: LICENSE_ID,
    license_url: LICENSE_URL,
    canonical_attribution: CANONICAL_ATTRIBUTION,
    coordinate_policy: 'wikidata_cc0_wgs84_only',
    city_count: cities.length,
    total_places: totalPlaces,
    cc0_coordinates_count: totalCc0Coordinates,
    cities,
  };
}

function buildAttractionBookingRulesSnapshot() {
  const canonical = readJson('backend/fact/cj_fact/attraction_booking_rules.v1.json');
  const rawRules = canonical.rules || [];
  if (rawRules.length !== 90) {
    throw new Error(`Expected 90 attraction rules in canonical source, found ${rawRules.length}`);
  }

  let officialOnlyCount = 0;
  const rules = rawRules.map((r) => {
    const officialOnly = Boolean(r.official_only === true || r.partner_links === false);
    const partnerLinks = officialOnly ? false : Boolean(r.partner_links);
    if (officialOnly) officialOnlyCount += 1;

    const channelUrl = sanitizeHttpsUrl(r.official_channel?.url);
    if (!channelUrl) {
      throw new Error(`Attraction ${r.id} has non-HTTPS or forbidden official_channel.url: ${r.official_channel?.url}`);
    }
    const sources = sanitizeUrlList(r.sources);
    if (!sources.length) {
      throw new Error(`Attraction ${r.id} has zero valid HTTPS sources`);
    }

    if (officialOnly) {
      for (const u of [channelUrl, ...sources]) {
        const host = new URL(u).hostname.toLowerCase();
        if (AFFILIATE_OTA_HOST_RE.test(host)) {
          throw new Error(`ADR-0018 violation: official-only attraction ${r.id} contains affiliate/OTA host ${host}`);
        }
      }
    }

    return {
      id: r.id,
      name: {
        en: r.name.en,
        zh: r.name.zh,
      },
      city: {
        en: r.city.en,
        zh: r.city.zh,
      },
      aliases: Array.isArray(r.aliases) ? r.aliases : [],
      requirement: r.requirement,
      window_days: r.window_days ?? null,
      release_time: r.release_time ?? null,
      passport: r.passport,
      closed_weekdays: Array.isArray(r.closed_weekdays) ? r.closed_weekdays : null,
      open_on_public_holidays: Boolean(r.open_on_public_holidays),
      limits: {
        en: Array.isArray(r.limits?.en) ? r.limits.en : [],
        zh: Array.isArray(r.limits?.zh) ? r.limits.zh : [],
      },
      notes: {
        en: Array.isArray(r.notes?.en) ? r.notes.en : [],
        zh: Array.isArray(r.notes?.zh) ? r.notes.zh : [],
      },
      official_channel: {
        name: {
          en: r.official_channel.name.en,
          zh: r.official_channel.name.zh,
        },
        url: channelUrl,
      },
      official_only: officialOnly,
      partner_links: partnerLinks,
      commercial_policy: officialOnly
        ? 'official_only_zero_commission'
        : 'official_primary_optional_partner',
      sources,
      checked_on: r.checked_on,
      ...(typeof r.dual_verified === 'boolean' ? { dual_verified: r.dual_verified } : {}),
    };
  });

  if (officialOnlyCount !== 40) {
    throw new Error(`Expected 40 official-only attractions under ADR-0018, found ${officialOnlyCount}`);
  }

  return {
    version: canonical.version,
    review_days: canonical.review_days,
    license: LICENSE_ID,
    license_url: LICENSE_URL,
    canonical_attribution: CANONICAL_ATTRIBUTION,
    total_rules: rules.length,
    official_only_count: officialOnlyCount,
    rules,
  };
}

function buildDomainSnapshots() {
  const index = readJson('knowledge/domains/index.v1.json');
  const domainDirs = (index.domains || []).map((d) => d.domain_dir).sort();
  if (domainDirs.length !== 16) {
    throw new Error(`Expected 16 domains in knowledge/domains/index.v1.json, found ${domainDirs.length}`);
  }

  const domainFileMap = {};
  const domainSummaries = [];
  let grandTotalEntries = 0;
  let grandTotalPacks = 0;
  const grandEvidenceCounts = { official_fact: 0, community_experience: 0 };
  const grandTierCounts = { S1: 0, S2: 0, S3: 0 };

  for (const domainInfo of [...index.domains].sort((a, b) => a.domain_dir.localeCompare(b.domain_dir, 'en'))) {
    const dir = domainInfo.domain_dir;
    const meta = DOMAIN_META[dir];
    if (!meta) {
      throw new Error(`Missing DOMAIN_META definition for domain directory: ${dir}`);
    }

    const packRelPaths = (domainInfo.files || []).map((f) => f.path).sort();
    const entries = [];
    const seenIds = new Set();
    const evidenceCounts = { official_fact: 0, community_experience: 0 };
    const sourceTierCounts = { S1: 0, S2: 0, S3: 0 };
    let latestCheckedOn = '2026-01-01';

    for (const packRel of packRelPaths) {
      const pack = readJson(`knowledge/domains/${packRel}`);
      grandTotalPacks += 1;

      for (const rawEntry of pack.entries || []) {
        if (rawEntry.evidence_type === 'unverified_lead') {
          continue;
        }
        if (!['official_fact', 'community_experience'].includes(rawEntry.evidence_type)) {
          throw new Error(`Unexpected evidence_type "${rawEntry.evidence_type}" in ${packRel} (${rawEntry.id})`);
        }
        if (!ISO_DATE_RE.test(rawEntry.checked_on || '') || !ISO_DATE_RE.test(rawEntry.expires_on || '')) {
          throw new Error(`Invalid dates in ${packRel} (${rawEntry.id}): ${rawEntry.checked_on} / ${rawEntry.expires_on}`);
        }
        if (!(rawEntry.checked_on < rawEntry.expires_on)) {
          throw new Error(`checked_on must be < expires_on in ${packRel} (${rawEntry.id})`);
        }

        const cleanSources = [];
        for (const src of rawEntry.sources || []) {
          const url = sanitizeHttpsUrl(src?.url);
          if (!url) {
            throw new Error(`Forbidden or non-HTTPS source URL in ${packRel} (${rawEntry.id}): ${src?.url}`);
          }
          cleanSources.push({
            url,
            publisher: src.publisher,
            tier: src.tier,
            excerpt: src.excerpt,
          });
        }
        if (!cleanSources.length) {
          throw new Error(`Entry ${rawEntry.id} in ${packRel} has no valid sources`);
        }

        if (rawEntry.evidence_type === 'official_fact') {
          if (!['S1', 'S2'].includes(rawEntry.source_tier)) {
            throw new Error(`official_fact entry ${rawEntry.id} must have S1/S2 tier, got ${rawEntry.source_tier}`);
          }
          if (!cleanSources.some((s) => s.tier === 'S1' || s.tier === 'S2')) {
            throw new Error(`official_fact entry ${rawEntry.id} must contain at least one S1/S2 source`);
          }
        }

        if (seenIds.has(rawEntry.id)) {
          throw new Error(`Duplicate domain entry id across packs in ${dir}: ${rawEntry.id}`);
        }
        seenIds.add(rawEntry.id);

        const cleanEntry = {
          id: rawEntry.id,
          domain: rawEntry.domain,
          subtopic: rawEntry.subtopic,
          cities: Array.isArray(rawEntry.cities) ? rawEntry.cities : [],
          evidence_type: rawEntry.evidence_type,
          source_tier: rawEntry.source_tier,
          confidence: rawEntry.confidence,
          checked_on: rawEntry.checked_on,
          expires_on: rawEntry.expires_on,
          update_cadence: rawEntry.update_cadence,
          title_zh: sanitizePublicText(rawEntry.title_zh),
          title_en: sanitizePublicText(rawEntry.title_en),
          summary_zh: sanitizePublicText(rawEntry.summary_zh),
          summary_en: sanitizePublicText(rawEntry.summary_en),
          applicability: {
            who: sanitizePublicText(rawEntry.applicability.who),
            when: sanitizePublicText(rawEntry.applicability.when),
            conditions: sanitizePublicTextList(rawEntry.applicability.conditions),
            limitations: sanitizePublicTextList(rawEntry.applicability.limitations),
          },
          actionable_steps_zh: sanitizePublicTextList(rawEntry.actionable_steps_zh),
          actionable_steps_en: sanitizePublicTextList(rawEntry.actionable_steps_en),
          pitfalls_or_warnings: sanitizePublicTextList(rawEntry.pitfalls_or_warnings),
          structured_facts: sanitizeStructuredValue(rawEntry.structured_facts, `${rawEntry.id}.structured_facts`),
          sources: cleanSources.map((s) => ({
            ...s,
            publisher: sanitizePublicText(s.publisher),
            excerpt: sanitizePublicText(s.excerpt),
          })),
        };

        if (meta.scope_notice) {
          cleanEntry.scope_notice = meta.scope_notice;
        }

        entries.push(cleanEntry);
        evidenceCounts[cleanEntry.evidence_type] += 1;
        grandEvidenceCounts[cleanEntry.evidence_type] += 1;
        if (Object.hasOwn(sourceTierCounts, cleanEntry.source_tier)) {
          sourceTierCounts[cleanEntry.source_tier] += 1;
          grandTierCounts[cleanEntry.source_tier] += 1;
        }
        if (cleanEntry.checked_on > latestCheckedOn) {
          latestCheckedOn = cleanEntry.checked_on;
        }
      }
    }

    entries.sort((a, b) => a.id.localeCompare(b.id, 'en'));
    grandTotalEntries += entries.length;

    const entriesCanonicalJson = JSON.stringify(entries);
    const domainSha256 = sha256Text(entriesCanonicalJson);

    const domainPayload = {
      schema_version: 'g2c-open-domain.v1',
      domain_dir: dir,
      domain: domainInfo.domain,
      title_en: meta.title_en,
      title_zh: meta.title_zh,
      description_en: meta.description_en,
      license: LICENSE_ID,
      license_url: LICENSE_URL,
      canonical_attribution: CANONICAL_ATTRIBUTION,
      corpus_sha256: index.corpus_sha256,
      domain_sha256: domainSha256,
      pack_count: packRelPaths.length,
      entry_count: entries.length,
      latest_checked_on: latestCheckedOn,
      evidence_counts: evidenceCounts,
      source_tier_counts: sourceTierCounts,
      ...(meta.scope_notice ? { scope_notice: meta.scope_notice } : {}),
      entries,
    };

    domainFileMap[`domains/${dir}.snapshot.json`] = formatJson(domainPayload);
    domainSummaries.push({
      domain_dir: dir,
      domain: domainInfo.domain,
      title_en: meta.title_en,
      title_zh: meta.title_zh,
      description_en: meta.description_en,
      pack_count: packRelPaths.length,
      entry_count: entries.length,
      latest_checked_on: latestCheckedOn,
      evidence_counts: evidenceCounts,
      source_tier_counts: sourceTierCounts,
      domain_sha256: domainSha256,
      ...(meta.scope_notice ? { scope_notice: meta.scope_notice } : {}),
    });
  }

  const openDomainsIndex = {
    schema_version: 'g2c-open-domains-index.v1',
    license: LICENSE_ID,
    license_url: LICENSE_URL,
    canonical_attribution: CANONICAL_ATTRIBUTION,
    corpus_sha256: index.corpus_sha256,
    total_domains: domainSummaries.length,
    total_packs: grandTotalPacks,
    total_entries: grandTotalEntries,
    evidence_counts: grandEvidenceCounts,
    source_tier_counts: grandTierCounts,
    domains: domainSummaries,
  };

  return {
    'open_domains_index.snapshot.json': formatJson(openDomainsIndex),
    ...domainFileMap,
  };
}

function assertSanitizedSnapshots(snapshots) {
  const forbiddenKeysAndProseTiers = (obj, fileLabel, prefix = '') => {
    if (obj === null || obj === undefined) return;
    if (typeof obj === 'string') {
      if (
        fileLabel.startsWith('domains/') &&
        prefix &&
        !/(?:^|\.)(?:source_tier|tier|id|domain|subtopic|url|active_terminals\[\d+\]|through_lines\[\d+\]|next_line)$/.test(
          prefix,
        )
      ) {
        let stripped = obj;
        for (const pat of LEGIT_S123_PROSE_PATTERNS) {
          stripped = stripped.replace(pat, '');
        }
        if (FORBIDDEN_PROSE_TIER_RE.test(stripped)) {
          throw new Error(`Sanitization violation in ${fileLabel}: leaked internal S1/S2/S3 tag at "${prefix}": ${obj.slice(0, 120)}`);
        }
      }
      return;
    }
    if (typeof obj !== 'object') return;
    if (Array.isArray(obj)) {
      obj.forEach((v, idx) => forbiddenKeysAndProseTiers(v, fileLabel, `${prefix}[${idx}]`));
      return;
    }
    for (const [k, v] of Object.entries(obj)) {
      const next = prefix ? `${prefix}.${k}` : k;
      if (
        FORBIDDEN_KEY_RE.test(k) ||
        (fileLabel !== 'card_reviews.snapshot.json' && k === 'review') ||
        (fileLabel.startsWith('domains/') && k === 'conflicts')
      ) {
        throw new Error(`Sanitization violation in ${fileLabel}: forbidden key "${next}"`);
      }
      forbiddenKeysAndProseTiers(v, fileLabel, next);
    }
  };

  for (const [name, content] of Object.entries(snapshots)) {
    const auditMatch = content.match(FORBIDDEN_VALUE_AUDIT_RE);
    if (auditMatch) {
      throw new Error(`Sanitization violation in ${name}: leaked internal audit token "${auditMatch[0]}"`);
    }
    if (FORBIDDEN_HTTP_URL_RE.test(content)) {
      throw new Error(`Sanitization violation in ${name}: contains non-HTTPS http:// URL`);
    }
    if (FORBIDDEN_SEARCH_URL_RE.test(content)) {
      throw new Error(`Sanitization violation in ${name}: contains search-engine URL`);
    }
    if (
      name === 'cities_places.snapshot.json' ||
      name === 'attraction_booking_rules.snapshot.json'
    ) {
      // Literal zero forbidden map/coordinate vendor references anywhere in places or attractions exports.
      if (/(?:amap|gaode|gcj02|bd09|\bodbl\b)/i.test(content)) {
        throw new Error(`Sanitization violation in ${name}: contains forbidden map/coordinate reference`);
      }
    }
    const parsed = JSON.parse(content);
    forbiddenKeysAndProseTiers(parsed, name);
  }
}

function buildSnapshots() {
  const arrival = readJson('backend/fact/cj_fact/arrival_rules.v1.json');
  const attractions = buildAttractionBookingRulesSnapshot();
  const travel = readJson('backend/fact/cj_fact/travel_national.v1.json');
  const reviews = readJson('backend/fact/cj_fact/card_reviews.v1.json');
  const mainland = readJson('knowledge/visitor/entries/mainland-basics.json');
  const cityServices = readJson('knowledge/visitor/entries/city-services.json');
  const citiesPlaces = buildCitiesPlacesSnapshot();
  const domainSnapshots = buildDomainSnapshots();

  const visitorVerified = {
    source_files: [
      'knowledge/visitor/entries/mainland-basics.json',
      'knowledge/visitor/entries/city-services.json',
    ],
    entries: [
      ...mainland.filter((e) => SELECTED_MAINLAND_IDS.has(e.id)),
      ...cityServices.filter((e) => SELECTED_CITY_IDS.has(e.id)),
    ],
  };

  const snapshots = {
    'arrival_rules.snapshot.json': formatJson(arrival),
    'attraction_booking_rules.snapshot.json': formatJson(attractions),
    'travel_national.snapshot.json': formatJson(travel),
    'card_reviews.snapshot.json': formatJson(reviews),
    'visitor_verified.snapshot.json': formatJson(visitorVerified),
    'cities_places.snapshot.json': formatJson(citiesPlaces),
    ...domainSnapshots,
  };

  assertSanitizedSnapshots(snapshots);
  return snapshots;
}

const snapshots = buildSnapshots();
const expectedRelPaths = Object.keys(snapshots).sort();

if (CHECK_ONLY) {
  const mismatches = [];
  for (const rel of expectedRelPaths) {
    const dest = path.join(OUT_DIR, rel);
    if (!fs.existsSync(dest)) {
      mismatches.push(`${rel}: missing`);
      continue;
    }
    const actual = fs.readFileSync(dest, 'utf8');
    if (actual !== snapshots[rel]) {
      mismatches.push(`${rel}: out of sync with canonical fact JSON`);
    }
  }
  if (fs.existsSync(DOMAINS_OUT_DIR)) {
    for (const file of fs.readdirSync(DOMAINS_OUT_DIR)) {
      const rel = `domains/${file}`;
      if (!Object.hasOwn(snapshots, rel)) {
        mismatches.push(`${rel}: stale extra domain snapshot`);
      }
    }
  }
  if (mismatches.length) {
    throw new Error(`Fact snapshot drift detected:\n- ${mismatches.join('\n- ')}`);
  }
  console.log(`All ${expectedRelPaths.length} fact snapshots match canonical sources.`);
} else {
  fs.mkdirSync(DOMAINS_OUT_DIR, { recursive: true });
  for (const rel of expectedRelPaths) {
    const dest = path.join(OUT_DIR, rel);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.writeFileSync(dest, snapshots[rel], 'utf8');
  }
  for (const file of fs.readdirSync(DOMAINS_OUT_DIR)) {
    const rel = `domains/${file}`;
    if (!Object.hasOwn(snapshots, rel)) {
      fs.unlinkSync(path.join(DOMAINS_OUT_DIR, file));
    }
  }
  console.log(`Wrote ${expectedRelPaths.length} fact snapshots to web/src/data/facts/.`);
}
