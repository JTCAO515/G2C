// T08: 9-language i18n dictionary for China Public Holidays, Crowd Heatmap & Weather Planner (2026–2027).
// Strict SSOT rule: ZERO unsourced 2026 Mid-Autumn date (2026-09-25 never appears).
// High-altitude notes strictly non-clinical travel pacing guidance + China emergency 120.
import type { ToolLocale } from '../guides-types';
import type {
  ClimateHazardCode,
  ClimateRegionId,
  CrowdTier,
  HolidayKey,
} from '../../lib/holiday-crowd-calendar';

export interface HolidayCrowdCopy {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  lastVerifiedLabel: string;
  startDateLabel: string;
  endDateLabel: string;
  regionLabel: string;
  checkBtn: string;
  exportIcsBtn: string;
  icsHint: string;
  errorInvalidDates: string;
  errorEndBeforeStart: string;
  errorRangeTooLong: string;
  tierLabels: Record<CrowdTier, string>;
  verdictSummary: Record<CrowdTier, { title: string; body: string }>;
  makeupBonusHeading: string;
  makeupBonusInRange: string;
  makeupBonusNearby: string;
  tradeFairAlertFmt: string; // {fair} {dates}
  fairNames: { canton_fair: string; ciie_shanghai: string };
  unverified2026CircularNote: string;
  highAltitudeNonClinicalNote: string;
  dayGridHeading: string;
  hazardsHeading: string;
  holidayNames: Record<HolidayKey, string>;
  regionNames: Record<ClimateRegionId, string>;
  hazardLabels: Record<ClimateHazardCode, string>;
  monthShorts: [string, string, string, string, string, string, string, string, string, string, string, string];
  comfortLabels: { prime: string; caution: string; extreme: string };
  scheduleTableHeading: string;
  scheduleTableHeaders: [string, string, string, string];
  check2026CircularCell: string;
  makeupLabel: string;
  matrixTableHeading: string;
  matrixRegionCol: string;
  disclaimerHeading: string;
  disclaimerBody: string;
  sourceLabels: Record<string, string>;
  relatedHeading: string;
  relatedDesc: string;
  relatedPlanBtn: string;
  relatedTicketsBtn: string;
  faqs: Array<{ q: string; a: string }>;
}

export const HOLIDAY_CROWD_I18N: Record<ToolLocale, HolidayCrowdCopy> = {
  en: {
    seoTitle: 'China Public Holidays & Crowd Heatmap (2026–2027) — Go2China',
    seoDesc:
      'Check official 2026–2027 China holidays (Spring Festival, May Day, Golden Week), make-up workday crowd drops, and regional monsoon/heat/winter alerts.',
    eyebrow: 'Official 2026–2027 holidays & climate matrix · S1 verified',
    heading: 'China public holidays, crowd heatmap & weather planner (2026–2027)',
    answerFirst:
      'Avoid China’s three extreme nationwide crowd peaks: Spring Festival (2026-02-15..23 & 2027-02-05..13 within the 40-day Chunyun rush), May Day (May 1–5), and National Day Golden Week (Oct 1–7). Adjusted make-up workdays right after Golden Weeks (e.g., 2026-05-09, 2026-10-10, 2027-05-08, 2027-10-09) turn weekends into sharp off-peak crowd drops.',
    lastVerifiedLabel: 'Schedule verified',
    startDateLabel: 'Trip start date (2026–2027)',
    endDateLabel: 'Trip end date (max 60 days)',
    regionLabel: 'Destination region (for seasonal climate & trade fair alerts)',
    checkBtn: 'Analyze crowd & climate window',
    exportIcsBtn: 'Export holiday avoidance reminder (.ics)',
    icsHint: 'Exports a browser-local .ics reminder summarizing your trip window and make-up workday crowd tips.',
    errorInvalidDates: 'Please enter valid start and end dates.',
    errorEndBeforeStart: 'End date must be on or after start date.',
    errorRangeTooLong: 'Please select a trip window of 60 days or fewer for day-by-day heatmap display.',
    tierLabels: {
      extreme_red: 'Extreme crowd redline',
      peak_orange: 'Elevated peak / fair',
      makeup_workday_bonus: 'Make-up workday crowd drop',
      shoulder_green: 'Normal / shoulder window',
    },
    verdictSummary: {
      extreme_red: {
        title: 'Overlaps an extreme China Golden Week / Spring Festival peak',
        body: 'Expect sold-out 12306 trains (book exact T-14 drop), strict scenic-area capacity holds, and surging hotel rates. Shift dates if possible or stay fixed in one city.',
      },
      peak_orange: {
        title: 'Includes a short holiday, Chunyun/summer school peak, or major trade fair',
        body: 'Book Top 49 attractions and intercity rail right when release windows open; expect higher hotel rates during Canton Fair (Guangzhou) or CIIE (Shanghai).',
      },
      makeup_workday_bonus: {
        title: 'Hits an adjusted make-up workday weekend — sharp crowd drop bonus',
        body: 'Chinese offices and schools operate on adjusted make-up weekends, causing domestic attraction crowds to fall sharply compared to regular weekends.',
      },
      shoulder_green: {
        title: 'Clear of major verified national Golden Weeks',
        body: 'No overlapping major national holiday redlines in our verified 2026–2027 schedule. Review the regional climate alerts below for your chosen destination.',
      },
    },
    makeupBonusHeading: 'Make-up workday off-peak bonus',
    makeupBonusInRange: 'Make-up workday(s) inside your trip (lower domestic crowds):',
    makeupBonusNearby: 'Nearby make-up workday(s) within 7 days of your trip:',
    tradeFairAlertFmt: 'Trade fair hotel surge: {fair} ({dates}) — book early and compare final room rates.',
    fairNames: {
      canton_fair: 'Canton Fair (Guangzhou)',
      ciie_shanghai: 'CIIE Import Expo (Shanghai)',
    },
    unverified2026CircularNote:
      'Note: Only source-backed 2026 holiday windows (Spring Festival, Qingming, May Day, National Day) are pre-loaded; confirm 2026 New Year, Dragon Boat, or Mid-Autumn dates on the official State Council circular.',
    highAltitudeNonClinicalNote:
      'High-altitude travel pacing (non-clinical guidance only — not medical advice): Altitude discomfort can begin above 2,500 m. Plan gradual sleeping-elevation gains (≤500 m/day above 3,000 m), 48h light activity, hydration, and immediate descent + China emergency medical number 120 if severe symptoms occur.',
    dayGridHeading: 'Day-by-day crowd heatmap',
    hazardsHeading: 'Regional climate & seasonal alerts for your travel months',
    holidayNames: {
      new_year: "New Year's Day",
      spring_festival: 'Spring Festival (CNY)',
      qingming: 'Qingming Festival',
      may_day: 'May Day / Labor Day',
      dragon_boat: 'Dragon Boat Festival',
      mid_autumn: 'Mid-Autumn Festival',
      national_day: 'National Day Golden Week',
    },
    regionNames: {
      beijing_north: "Beijing, Xi'an & North China",
      shanghai_jiangnan: 'Shanghai, Hangzhou, Suzhou & Jiangnan',
      guangzhou_gba: 'Guangzhou, Shenzhen, HK & Xiamen (GBA / South Coast)',
      chengdu_chongqing: 'Chengdu, Chongqing & Wuhan (Yangtze Basin)',
      yunnan_guizhou: 'Yunnan, Guizhou & Guilin (Southwest)',
      harbin_northeast: 'Harbin, Changbai & Northeast China',
      high_altitude_west: 'Lhasa, Shangri-La & Jiuzhaigou (High-Altitude West)',
      silk_road_northwest: 'Dunhuang, Turpan & Hexi Silk Road',
    },
    hazardLabels: {
      prime_window: 'Prime sightseeing comfort window (crisp skies / mild weather)',
      spring_dust: 'North/Northwest spring dust & sandstorm caution (Mar–May; events typically 1–2 days)',
      meiyu_rain: 'Yangtze Meiyu plum rain season (Jun–Jul; keep indoor museum backups)',
      typhoon_coast: 'Southeast/South coast typhoon season (Jul–Sep; watch CMA Blue→Red alerts for rail/ferry halts)',
      extreme_heat_40c: '38–40°C+ extreme summer heat & humidity — schedule outdoor sites early morning/evening',
      extreme_cold_subzero: '-20°C to -30°C extreme cold (Harbin/NE) — non-cotton layers, inner-pocket phone & ziplock anti-condensation',
      unheated_damp_winter: 'South of Qinling-Huaihe line: no municipal central heating — check hotel AC/floor heating',
      high_altitude_pacing: 'High altitude (>2,500 m): gradual ascent pacing (≤500 m/day above 3,000 m, non-clinical; China emergency 120)',
      summer_school_crowds: 'China summer school vacation (mid-Jul to late Aug): fierce top-museum ticket competition (Tue–Thu quieter)',
      muddy_thaw: 'Early spring snow thaw / shoulder season in Northeast China',
      tibet_summer_flood: 'Tibet summer flood/landslide season — verify entire highway corridor, not just destination',
      central_heating_offpeak: 'Central heating indoors & quieter off-peak heritage crowds (outside Spring Festival)',
    },
    monthShorts: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
    comfortLabels: { prime: 'Prime', caution: 'Caution', extreme: 'Alert' },
    scheduleTableHeading: 'Verified 2026–2027 China public holidays & make-up workdays',
    scheduleTableHeaders: ['Holiday', '2026 verified dates', '2027 verified dates (all 7)', 'Crowd impact'],
    check2026CircularCell: 'Check official 2026 State Council circular',
    makeupLabel: 'Make-up workday(s)',
    matrixTableHeading: '12-month × 8-region seasonal weather & hazard heatmap',
    matrixRegionCol: 'Region',
    disclaimerHeading: 'Official calendar & weather reference disclaimer',
    disclaimerBody:
      'Compiled strictly from State Council / municipal holiday notices and meteorological advisories synced in Go2China’s open dataset. High-altitude and weather notes are general travel pacing tips only (not medical advice; China emergency medical hotline: 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        'Beijing Haidian Gov (EN): Official 2026 China Public Holiday Schedule',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        'Beijing Gov (EN): Official 2027 China Public Holiday Schedule',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        'State Council Circular Mirror: 2027 Statutory Holidays & Make-Up Days',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        'NDRC: 2027 Spring Festival Chunyun Travel Rush Notice',
    },
    relatedHeading: 'Ready to lock in attraction tickets or build your itinerary?',
    relatedDesc: 'Pair your low-crowd travel window with our Top 49 ticket release calendar or Trip Planner.',
    relatedPlanBtn: 'Open China Trip Planner',
    relatedTicketsBtn: 'Open Top 49 ticket release calendar',
    faqs: [
      {
        q: 'Which weeks in 2026–2027 have the heaviest travel crowds in China?',
        a: 'Spring Festival (2026-02-15..23 and 2027-02-05..13 within the 40-day Chunyun rush), May Day (May 1–5 in both years), and National Day Golden Week (Oct 1–7 in both years).',
      },
      {
        q: 'What is a China make-up workday (调休) and why is it a travel hack?',
        a: 'To create 5- to 9-day national holidays, China designates adjacent Saturdays or Sundays (such as 2026-05-09, 2026-10-10, 2027-05-08, 2027-10-09) as official workdays. Local residents return to offices and schools, causing scenic-area crowds to drop sharply.',
      },
      {
        q: 'When is the best overall weather window to visit China?',
        a: 'Mid-September through mid-November (strictly avoiding Oct 1–7 National Day Golden Week) and April through May (avoiding May 1–5) offer the best nationwide weather balance.',
      },
      {
        q: 'Why does the Qinling–Huaihe winter heating line matter for travelers?',
        a: 'Northern cities like Beijing and Xi’an have municipal central heating in winter, while Yangtze and southern cities like Shanghai, Hangzhou, and Chengdu rely on hotel AC or floor heating — always confirm indoor heating when booking winter stays south of the Yangtze.',
      },
    ],
  },
  zh: {
    seoTitle: '中国法定节假日避坑与全国气候拥挤热力日历（2026–2027）— Go2China',
    seoDesc:
      '输入出行日期与区域，标红 2026–2027 春节、五一、国庆黄金周与春运/广交会客流峰值，挖掘调休补班周末错峰红利，并查看 12 月 × 8 大区域气候灾害热力图。',
    eyebrow: '2026–2027 官假调休 & 区域气候热力图 · S1 核验',
    heading: '中国法定节假日避坑与全国气候拥挤热力日历（2026–2027）',
    answerFirst:
      '避开全国三大极限客流红线：春节（2026-02-15..23、2027-02-05..13 及 40 天春运）、五一（5 月 1–5 日）、国庆黄金周（10 月 1–7 日）。黄金周后的调休补班周末（如 2026-05-09、2026-10-10、2027-05-08、2027-10-09）国内返岗返校，景区客流会断崖回落，是极佳错峰红利日。',
    lastVerifiedLabel: '日历核验日期',
    startDateLabel: '出发日期（2026–2027）',
    endDateLabel: '返程日期（单次最多查询 60 天）',
    regionLabel: '目的地大区（匹配季节气候与大型展会提示）',
    checkBtn: '生成拥挤与气候热力分析',
    exportIcsBtn: '导出避峰行程提醒（.ics）',
    icsHint: '端侧本地生成 .ics 日历，记录本次行程区间及周边调休错峰红利日。',
    errorInvalidDates: '请输入有效的出发和返程日期。',
    errorEndBeforeStart: '返程日期须不早于出发日期。',
    errorRangeTooLong: '逐日热力图单次最多支持 60 天，请缩短日期区间。',
    tierLabels: {
      extreme_red: '极限客流红线',
      peak_orange: '次高峰 / 大型展会',
      makeup_workday_bonus: '调休补班错峰红利',
      shoulder_green: '常规 / 舒适错峰期',
    },
    verdictSummary: {
      extreme_red: {
        title: '行程重叠春节 / 五一 / 国庆极限拥挤黄金周',
        body: '12306 火车票开售即秒空（务必按 T-14 卡点预约）、热门景区易触发限流停售、酒店涨幅显著。建议错峰挪期，或固定单城深度游减少跨城换乘。',
      },
      peak_orange: {
        title: '行程含小长假、春运/暑期研学高峰或大型展会窗口',
        body: '请提前卡点预订 Top 49 热门景区与高铁票；广州广交会或上海进博会期间请尽早锁房并对比最终含税房价。',
      },
      makeup_workday_bonus: {
        title: '命中调休补班周末——景区客流断崖回落红利日',
        body: '调休补班的周六/周日国内上班族与学生正常出勤，热门博物馆与景区拥挤度显著低于普通周末。',
      },
      shoulder_green: {
        title: '避开了已核验的全国大型黄金周红线',
        body: '所选日期未与已核验的春节、五一或国庆黄金周重叠。请结合下方所选区域的月度气候提示安排装备与室内备选。',
      },
    },
    makeupBonusHeading: '调休补班错峰红利提示',
    makeupBonusInRange: '行程内包含的调休补班错峰日（客流低谷）：',
    makeupBonusNearby: '行程前后 7 天内的调休补班错峰日：',
    tradeFairAlertFmt: '展会订房峰值提示：{fair}（{dates}）——请提前查新公告、锁定房型并保留确认单。',
    fairNames: {
      canton_fair: '广州广交会',
      ciie_shanghai: '上海进博会（CIIE）',
    },
    unverified2026CircularNote:
      '数据严谨声明：2026 年仅预置已入库核验的春节、清明、五一与国庆假期；2026 年元旦、端午及中秋安排请直接查阅国务院官方通知，本工具绝不编造未核实日期。',
    highAltitudeNonClinicalNote:
      '高海拔旅行节奏参考（仅作行程节奏建议，绝非医疗或处方意见）：海拔 2,500 米以上即可出现高原反应；建议 3,000 米以上每日睡眠海拔爬升 ≤500 米、抵后 48 小时低强度活动与充分补水；如出现严重不适立即下撤低海拔并拨打中国急救电话 120。',
    dayGridHeading: '逐日客流热力图',
    hazardsHeading: '所选区域出行月份的气候与季节提示',
    holidayNames: {
      new_year: '元旦',
      spring_festival: '春节',
      qingming: '清明节',
      may_day: '劳动节（五一）',
      dragon_boat: '端午节',
      mid_autumn: '中秋节',
      national_day: '国庆黄金周',
    },
    regionNames: {
      beijing_north: '北京、西安与华北',
      shanghai_jiangnan: '上海、杭州、苏州与江南',
      guangzhou_gba: '广州、深圳、香港与厦门（华南沿海/大湾区）',
      chengdu_chongqing: '成都、重庆与武汉（川渝/长江流域）',
      yunnan_guizhou: '云南、贵州与桂林（西南）',
      harbin_northeast: '哈尔滨、长白山与东北',
      high_altitude_west: '拉萨、香格里拉与九寨沟（西部高海拔）',
      silk_road_northwest: '敦煌、吐鲁番与河西丝路',
    },
    hazardLabels: {
      prime_window: '全国优选舒适旅行窗口（体感温和、能见度佳）',
      spring_dust: '北方/西北春季沙尘提示（3–5 月，单次通常 1–2 天，注意航班与防护）',
      meiyu_rain: '江淮/江南梅雨季（6–7 月降雨集中，建议户外与室内博物馆成对备选）',
      typhoon_coast: '东南/华南沿海台风季（7–9 月，关注蓝→红四级预警与高铁/轮渡停运）',
      extreme_heat_40c: '38–40°C+ 极端酷暑高湿——户外景点尽量放清晨与傍晚，注意防晒补水',
      extreme_cold_subzero: '-20°C 至 -30°C 极寒冰雪（哈尔滨/东北）——去棉分层穿搭、贴身兜放手机防关机、密封袋防起雾',
      unheated_damp_winter: '秦岭—淮河以南无集中市政供暖——冬季订房请确认空调制热或地暖',
      high_altitude_pacing: '高海拔（>2,500 米）：阶梯适应（>3,000 米日升 ≤500 米，非临床建议；急救 120）',
      summer_school_crowds: '全国暑期亲子研学高峰（7 月中–8 月下旬）：顶级博物馆放票极抢手，周二至周四相对缓和',
      muddy_thaw: '东北初春冰雪消融期（路面湿滑、冰雪景观收尾）',
      tibet_summer_flood: '西藏夏季汛期——出行须查全程公路与河谷地质预警，不仅看目的地天气',
      central_heating_offpeak: '室内市政集中供暖且古迹淡季少人（避开春节假期）',
    },
    monthShorts: ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'],
    comfortLabels: { prime: '优选', caution: '注意', extreme: '预警' },
    scheduleTableHeading: '2026–2027 中国官方节假日与调休补班核验总表',
    scheduleTableHeaders: ['节假日', '2026 年已核验日期', '2027 年全量 7 假日期', '客流等级'],
    check2026CircularCell: '请查 2026 国务院官方通告',
    makeupLabel: '调休补班',
    matrixTableHeading: '全国 12 个月 × 8 大区域气候与灾害热力表',
    matrixRegionCol: '区域',
    disclaimerHeading: '节假日与气候信息参考声明',
    disclaimerBody:
      '全部日期严格同步自 Go2China 开放数据集收录的国务院/地方政务通告与气象指引。高海拔与气候建议仅作行程节奏参考，不构成医疗意见（中国医疗急救电话：120）。',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        '北京市海淀区政务网（英文）：2026 年法定节假日安排',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        '北京市政务网（英文）：2027 年法定节假日安排',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        '国务院办公厅 2027 年部分节假日安排通知转载',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        '国家发改委：2027 年春运出行形势与部署通知',
    },
    relatedHeading: '选好低客流日期后，开始锁定门票或生成行程？',
    relatedDesc: '搭配 Top 49 景区放票倒计时或中国行程规划页，提前抢占官方名额。',
    relatedPlanBtn: '打开中国行程规划页',
    relatedTicketsBtn: '打开 Top 49 景区放票日历',
    faqs: [
      {
        q: '2026–2027 年中国客流最极限拥挤的是哪几周？',
        a: '三大核心红线为：春节（2026-02-15..23、2027-02-05..13 及前后 40 天春运）、五一劳动节（5 月 1–5 日）、国庆黄金周（10 月 1–7 日）。',
      },
      {
        q: '什么是“调休补班周末”，为什么适合错峰游？',
        a: '为拼出 5–9 天长假，官方会将节前后的部分周六或周日调为工作日（如 2026-05-09、2026-10-10、2027-05-08、2027-10-09）。当天国内上班上课，景区客流较普通周末大幅下降。',
      },
      {
        q: '全年去中国气候与客流最平衡的季节是什么时候？',
        a: '9 月中旬至 11 月中旬（严格避开 10 月 1–7 日国庆）与 4 月至 5 月（避开 5 月 1–5 日五一）是全国综合体验最佳的两大黄金窗口。',
      },
      {
        q: '为什么冬季去上海/杭州/成都要关注“秦岭—淮河供暖线”？',
        a: '秦岭—淮河以北（北京、西安、东北）普遍有室内集中供暖，而长江流域及南方无市政集中供暖，冬季室内阴冷，订房务必确认空调制热或地暖配置。',
      },
    ],
  },
  ja: {
    seoTitle: '中国祝日・混雑ヒートマップ＆気候プランナー（2026–2027）— Go2China',
    seoDesc:
      '2026–2027年の中国法定祝日（春節・労働節・国慶節）、振替出勤日の狙い目穴場、梅雨・台風・猛暑・極寒の地域別気候アラートを日程入力で一括判定。',
    eyebrow: '2026–2027公式祝日＆地域気候マトリクス · S1検証済',
    heading: '中国法定祝日・混雑ヒートマップ＆季節気候プランナー（2026–2027）',
    answerFirst:
      '中国の三大極限混雑期は春節（2026/2/15–23・2027/2/5–13、春運40日間）、労働節（5/1–5）、国慶節（10/1–7）です。連休直後の振替出勤週末（2026/5/9、2026/10/10、2027/5/8、2027/10/9等）は国内客が激減する絶好の穴場日となります。',
    lastVerifiedLabel: '日程検証日',
    startDateLabel: '出発日（2026–2027）',
    endDateLabel: '帰国日（最大60日間）',
    regionLabel: '訪問エリア（季節気候・展示会アラート連動）',
    checkBtn: '混雑・気候を分析',
    exportIcsBtn: '混雑回避リマインダー出力（.ics）',
    icsHint: '旅行期間と振替出勤穴場日のメモをブラウザ内で.ics生成します。',
    errorInvalidDates: '有効な出発日・帰国日を入力してください。',
    errorEndBeforeStart: '帰国日は出発日以降に設定してください。',
    errorRangeTooLong: '日別ヒートマップは最大60日間まで対応しています。',
    tierLabels: {
      extreme_red: '極限混雑レッド',
      peak_orange: '混雑ピーク／展示会',
      makeup_workday_bonus: '振替出勤・穴場日',
      shoulder_green: '通常／快適シーズン',
    },
    verdictSummary: {
      extreme_red: {
        title: '春節・労働節・国慶節の極限混雑期に重複しています',
        body: '12306鉄道の即完売、観光地の入場制限、ホテル高騰が見込まれます。日程調整か1都市滞在がおすすめです。',
      },
      peak_orange: {
        title: '連休・春運／夏休みまたは大型展示会（広交会・進博会）と重複',
        body: '主要49施設・鉄道は発売開始直後に確保し、広州広交会・上海進博会時期は早めにホテルを比較予約してください。',
      },
      makeup_workday_bonus: {
        title: '振替出勤の週末に該当 — 観光地が空く絶好の穴場日です',
        body: '国内の会社・学校が出勤日となるため、通常の週末より大幅に混雑が緩和されます。',
      },
      shoulder_green: {
        title: '主要な全国大型連休レッドラインを回避できています',
        body: '確認済みの大型連休と重複はありません。下の地域別気候アラートをご確認ください。',
      },
    },
    makeupBonusHeading: '振替出勤日（調休）オフピーク特典',
    makeupBonusInRange: '日程内の振替出勤日（混雑大幅低下）：',
    makeupBonusNearby: '前後7日以内の振替出勤日：',
    tradeFairAlertFmt: '大型展示会ホテル高騰注意：{fair}（{dates}）— 早めの比較予約を推奨します。',
    fairNames: { canton_fair: '広州交易会（広交会）', ciie_shanghai: '上海輸入博覧会（CIIE）' },
    unverified2026CircularNote:
      '注記：2026年は公式データ検証済みの春節・清明・労働節・国慶節のみ収録しています。2026年元旦・端午・中秋は国務院公式通知をご確認ください。',
    highAltitudeNonClinicalNote:
      '高地ペース配分の参考案内（医療助言ではありません）：標高2,500m超で高山症状が起こり得ます。3,000m以上は1日の就寝高度上昇を500m以下に抑え、48時間軽活動・水分補給を心がけ、重症時は直ちに下山し中国救急120番へ連絡してください。',
    dayGridHeading: '日別混雑ヒートマップ',
    hazardsHeading: '訪問月の地域別気候・季節アラート',
    holidayNames: {
      new_year: '元旦',
      spring_festival: '春節',
      qingming: '清明節',
      may_day: '労働節',
      dragon_boat: '端午節',
      mid_autumn: '中秋節',
      national_day: '国慶節ゴールデンウィーク',
    },
    regionNames: {
      beijing_north: '北京・西安・華北',
      shanghai_jiangnan: '上海・杭州・蘇州・江南',
      guangzhou_gba: '広州・深圳・香港・廈門（華南沿岸）',
      chengdu_chongqing: '成都・重慶・武漢（長江流域）',
      yunnan_guizhou: '雲南・貴州・桂林（西南）',
      harbin_northeast: 'ハルビン・長白山・東北',
      high_altitude_west: 'ラサ・シャングリラ・九寨溝（西部高地）',
      silk_road_northwest: '敦煌・トルファン・シルクロード',
    },
    hazardLabels: {
      prime_window: '観光ベストシーズン（穏やかな気候）',
      spring_dust: '華北・西北の春の黄砂注意（3〜5月、通常1〜2日）',
      meiyu_rain: '江南の梅雨（6〜7月、屋内観光の代替案を用意）',
      typhoon_coast: '華南・東南沿岸の台風季（7〜9月、鉄道・フェリー運休に注意）',
      extreme_heat_40c: '38〜40℃超の猛暑・高湿 — 朝夕中心の行動を推奨',
      extreme_cold_subzero: '−20〜−30℃極寒（ハルビン等）— 防寒重ね着・スマホ内ポケット保温・結露対策袋',
      unheated_damp_winter: '秦嶺淮河以南は集中暖房なし — 冬季はホテルの暖房設備を確認',
      high_altitude_pacing: '高地（>2,500m）：段階的順応（3,000m超は日500m以内・非医療参考・救急120）',
      summer_school_crowds: '夏休み繁忙期（7月中旬〜8月下旬）：人気博物館の予約競争が激化',
      muddy_thaw: '東北の雪解け端境期',
      tibet_summer_flood: 'チベット夏季増水期 — 目的地だけでなく移動経路全体の道路情報を確認',
      central_heating_offpeak: '室内集中暖房あり・春節以外のオフピーク観光に好適',
    },
    monthShorts: ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'],
    comfortLabels: { prime: '最適', caution: '注意', extreme: '警戒' },
    scheduleTableHeading: '2026–2027 中国公式祝日＆振替出勤一覧',
    scheduleTableHeaders: ['祝日', '2026年確認済日程', '2027年全7祝日', '混雑度'],
    check2026CircularCell: '2026年国務院公式通知を確認',
    makeupLabel: '振替出勤',
    matrixTableHeading: '12か月 × 8エリア 季節気候・注意ヒートマップ',
    matrixRegionCol: 'エリア',
    disclaimerHeading: '祝日・気候情報の参考案内',
    disclaimerBody:
      'Go2Chinaオープンデータセット収録の公式発表に基づきます。高地・気候情報は一般的な旅行計画の目安であり医療助言ではありません（救急：120）。',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        '北京市海淀区政府（英語）：2026年中国祝日日程',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        '北京市政府（英語）：2027年中国祝日日程',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        '国務院2027年祝日・振替出勤通知',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        '国家発展改革委員会：2027年春運通知',
    },
    relatedHeading: '空いている日程が決まったら次は予約準備',
    relatedDesc: '主要49施設の発売カレンダーや中国旅程プランナーへ進めます。',
    relatedPlanBtn: '中国旅程プランナーへ',
    relatedTicketsBtn: '主要49施設 発売カレンダーへ',
    faqs: [
      {
        q: '2026〜2027年に最も混雑する中国の時期はいつですか？',
        a: '春節（2026/2/15–23、2027/2/5–13と春運40日間）、労働節（5/1–5）、国慶節（10/1–7）の3期間です。',
      },
      {
        q: '中国の「振替出勤日（調休）」が旅行に有利な理由は？',
        a: '大型連休前後の土日が公式出勤日になるため（例：2026/5/9、2026/10/10、2027/5/8、2027/10/9）、観光地の混雑が通常の週末より大きく下がります。',
      },
      {
        q: '中国旅行のベストシーズンはいつですか？',
        a: '9月中旬〜11月中旬（10/1–7国慶節を除く）と4〜5月（5/1–5を除く）が全国的に最も快適です。',
      },
      {
        q: '冬に上海や成都へ行く際の暖房の注意点は？',
        a: '北京・西安など北部には集中暖房がありますが、長江以南は個別エアコン中心のため冬は暖房設備を事前確認しましょう。',
      },
    ],
  },
  ko: {
    seoTitle: '중국 공휴일 · 혼잡 히트맵 & 계절 기후 플래너 (2026–2027) — Go2China',
    seoDesc:
      '2026–2027 중국 공식 공휴일(춘절·노동절·국경절), 대체근무일 한산 구간 및 지역별 장마·태풍·폭염·혹한 경보를 여행 일정으로 즉시 확인하세요.',
    eyebrow: '2026–2027 공식 공휴일 & 지역 기후 매트릭스 · S1 검증',
    heading: '중국 공휴일 혼잡 히트맵 & 계절 기후 플래너 (2026–2027)',
    answerFirst:
      '중국 3대 극한 혼잡기는 춘절(2026-02-15..23, 2027-02-05..13 및 40일 춘윈), 노동절(5/1–5), 국경절 골든위크(10/1–7)입니다. 연휴 직후 대체근무 주말(2026-05-09, 2026-10-10, 2027-05-08, 2027-10-09 등)은 현지 출근·등교로 관광지가 크게 한산해집니다.',
    lastVerifiedLabel: '일정 검증일',
    startDateLabel: '출발일 (2026–2027)',
    endDateLabel: '귀국일 (최대 60일)',
    regionLabel: '여행 권역 (계절 기후·전시회 알림 반영)',
    checkBtn: '혼잡도 & 기후 분석',
    exportIcsBtn: '성수기 회피 알림 저장 (.ics)',
    icsHint: '선택한 일정과 대체근무일 한산 팁을 브라우저 로컬 .ics로 내보냅니다.',
    errorInvalidDates: '유효한 출발일과 귀국일을 입력하세요.',
    errorEndBeforeStart: '귀국일은 출발일 이후여야 합니다.',
    errorRangeTooLong: '일별 히트맵은 최대 60일까지 지원합니다.',
    tierLabels: {
      extreme_red: '극한 혼잡 레드라인',
      peak_orange: '준성수기 / 대형 전시회',
      makeup_workday_bonus: '대체근무일 한산 보너스',
      shoulder_green: '일반 / 쾌적 구간',
    },
    verdictSummary: {
      extreme_red: {
        title: '춘절·노동절·국경절 극한 혼잡 연휴와 겹칩니다',
        body: '12306 기차표 즉시 매진, 주요 명소 입장 제한 및 숙박비 급등이 예상됩니다. 일정 조정이나 단일 도시 체류를 권장합니다.',
      },
      peak_orange: {
        title: '단기 공휴일, 춘윈/여름방학 또는 대형 박람회(캔톤페어·CIIE)와 겹침',
        body: '49개 주요 명소와 고속철을 오픈 직후 예약하고, 광저우 캔톤페어·상하이 CIIE 기간에는 호텔을 미리 확보하세요.',
      },
      makeup_workday_bonus: {
        title: '대체근무 주말 포함 — 관광지 혼잡도가 급감하는 꿀구간입니다',
        body: '현지 직장·학교가 정상 근무하므로 일반 주말보다 훨씬 여유롭게 관람할 수 있습니다.',
      },
      shoulder_green: {
        title: '검증된 주요 전국 골든위크 레드라인을 피했습니다',
        body: '주요 대형 연휴와 겹치지 않습니다. 아래 지역별 계절 기후 알림을 함께 확인하세요.',
      },
    },
    makeupBonusHeading: '대체근무일(调休) 비수기 보너스',
    makeupBonusInRange: '일정 내 대체근무일 (혼잡도 급감):',
    makeupBonusNearby: '일정 전후 7일 이내 대체근무일:',
    tradeFairAlertFmt: '박람회 호텔 급등 주의: {fair} ({dates}) — 조기 예약 및 최종 요금 비교 필수.',
    fairNames: { canton_fair: '광저우 캔톤페어', ciie_shanghai: '상하이 수입박람회(CIIE)' },
    unverified2026CircularNote:
      '참고: 2026년은 공식 데이터 검증이 완료된 춘절·청명·노동절·국경절만 수록했습니다. 2026년 신정·단오·중추절은 국무원 공식 공고를 확인하세요.',
    highAltitudeNonClinicalNote:
      '고산지대 일정 페이스 안내 (비의료 참고 정보): 해발 2,500m 이상에서는 고산 증상이 나타날 수 있습니다. 3,000m 이상은 하루 수면 고도 상승 ≤500m, 도착 후 48시간 가벼운 활동·수분 섭취를 유지하고 심한 증상 시 즉시 하산 및 중국 응급 120 연락하세요.',
    dayGridHeading: '일별 혼잡 히트맵',
    hazardsHeading: '선택 권역의 월별 기후·계절 알림',
    holidayNames: {
      new_year: '신정',
      spring_festival: '춘절',
      qingming: '청명절',
      may_day: '노동절',
      dragon_boat: '단오절',
      mid_autumn: '중추절',
      national_day: '국경절 골든위크',
    },
    regionNames: {
      beijing_north: '베이징 · 시안 · 화북',
      shanghai_jiangnan: '상하이 · 항저우 · 쑤저우 · 강남',
      guangzhou_gba: '광저우 · 선전 · 홍콩 · 샤먼 (화남 연안)',
      chengdu_chongqing: '청두 · 충칭 · 우한 (창장 유역)',
      yunnan_guizhou: '윈난 · 구이저우 · 구이린 (서남)',
      harbin_northeast: '하얼빈 · 백두산 · 동북',
      high_altitude_west: '라싸 · 샹그릴라 · 주자이거우 (서부 고원)',
      silk_road_northwest: '둔황 · 투르판 · 실크로드',
    },
    hazardLabels: {
      prime_window: '최적 여행 적기 (쾌적한 날씨)',
      spring_dust: '화북·서북 봄 황사 주의 (3~5월, 보통 1~2일 지속)',
      meiyu_rain: '강남 장마철 메이위 (6~7월, 실내 박물관 대안 준비)',
      typhoon_coast: '동남·화남 연안 태풍기 (7~9월, 고속철·페리 운휴 주의)',
      extreme_heat_40c: '38~40°C+ 폭염·고습 — 이른 아침·저녁 위주 야외 일정 권장',
      extreme_cold_subzero: '-20~-30°C 극한 추위(하얼빈 등) — 레이어링·안주머니 휴대폰 보온·지퍼백 결로 방지',
      unheated_damp_winter: '친링-화이허 이남 중앙난방 미설치 — 겨울 숙소 난방 확인 필수',
      high_altitude_pacing: '고산(>2,500m): 점진적 고도 적응 (3,000m 이상 일 ≤500m, 비의료 참고 · 응급 120)',
      summer_school_crowds: '여름방학 가족·수학여행 피크 (7월 중~8월 하순): 인기 박물관 예매 경쟁 치열',
      muddy_thaw: '동북 초봄 해빙기',
      tibet_summer_flood: '티베트 여름 우기·산사태 주의 — 목적지뿐 아니라 이동 도로 전체 확인',
      central_heating_offpeak: '실내 중앙난방 완비 · 춘절 제외 비수기 유적 관람 최적',
    },
    monthShorts: ['1월', '2월', '3월', '4월', '5월', '6월', '7월', '8월', '9월', '10월', '11월', '12월'],
    comfortLabels: { prime: '최적', caution: '주의', extreme: '경보' },
    scheduleTableHeading: '2026–2027 중국 공식 공휴일 & 대체근무일 총정리',
    scheduleTableHeaders: ['공휴일', '2026 검증 일정', '2027 전체 7개 공휴일', '혼잡도'],
    check2026CircularCell: '2026 국무원 공식 공고 확인',
    makeupLabel: '대체근무일',
    matrixTableHeading: '12개월 × 8개 권역 계절 기후 히트맵',
    matrixRegionCol: '권역',
    disclaimerHeading: '공휴일·기후 참고 안내',
    disclaimerBody:
      'Go2China 오픈 데이터셋의 공식 발표에 근거합니다. 고산·기후 정보는 일반 여행 페이스 참고용이며 의학적 조언이 아닙니다(응급: 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        '베이징 하이뎬구 정부(영문): 2026 중국 공휴일 일정',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        '베이징시 정부(영문): 2027 중국 공휴일 일정',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        '국무원 2027 공휴일·대체근무 공고',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        '국가발전개혁위원회: 2027 춘윈 운송 공지',
    },
    relatedHeading: '한산한 일정을 잡으셨다면 티켓 오픈을 준비하세요',
    relatedDesc: '49개 주요 명소 티켓 달력이나 중국 일정 플래너로 이어서 계획할 수 있습니다.',
    relatedPlanBtn: '중국 일정 플래너 열기',
    relatedTicketsBtn: '49개 명소 티켓 달력 열기',
    faqs: [
      {
        q: '2026–2027년 중국에서 가장 붐비는 시기는 언제인가요?',
        a: '춘절(2026-02-15..23, 2027-02-05..13 및 춘윈 40일), 노동절(5/1–5), 국경절 골든위크(10/1–7)입니다.',
      },
      {
        q: '중국 대체근무일(调休)이 여행 꿀팁인 이유는 무엇인가요?',
        a: '연휴 전후 주말이 공식 근무일로 바뀌면서(예: 2026-05-09, 2026-10-10, 2027-05-08, 2027-10-09) 관광지 인파가 평소 주말보다 크게 줄어듭니다.',
      },
      {
        q: '중국 여행에 가장 좋은 시기는 언제인가요?',
        a: '9월 중순~11월 중순(10/1–7 국경절 제외)과 4~5월(5/1–5 제외)이 날씨와 혼잡도 균형이 가장 좋습니다.',
      },
      {
        q: '겨울 상하이·청두 숙소 예약 시 난방을 확인해야 하는 이유는?',
        a: '베이징·시안 등 북부는 중앙난방이 보편적이지만 창장 이남은 개별 에어컨 위주이므로 겨울철 숙소 난방을 미리 확인하는 것이 좋습니다.',
      },
    ],
  },
  fr: {
    seoTitle: 'Jours fériés Chine & carte d’affluence / météo (2026–2027) — Go2China',
    seoDesc:
      'Vérifiez les jours fériés officiels 2026–2027 en Chine (Nouvel An chinois, 1er mai, Semaine d’or), les week-ends rattrapés creux et les alertes climatiques régionales.',
    eyebrow: 'Jours fériés 2026–2027 & météo régionale · Vérifié',
    heading: 'Jours fériés en Chine, affluence et calendrier météo (2026–2027)',
    answerFirst:
      'Évitez les trois pics extrêmes en Chine : Fête du Printemps (15–23 fév. 2026 et 5–13 fév. 2027 au cœur du rush Chunyun de 40 j), 1er mai (1–5 mai) et Semaine d’or (1–7 oct.). Les week-ends travaillés de rattrapage juste après (ex. 09/05/2026, 10/10/2026, 08/05/2027, 09/10/2027) provoquent une chute brutale de l’affluence.',
    lastVerifiedLabel: 'Calendrier vérifié le',
    startDateLabel: 'Date de début du voyage (2026–2027)',
    endDateLabel: 'Date de fin (max 60 jours)',
    regionLabel: 'Région visitée (alertes météo & salons professionnels)',
    checkBtn: 'Analyser l’affluence et la météo',
    exportIcsBtn: 'Exporter le rappel de période (.ics)',
    icsHint: 'Génère localement un fichier .ics résumant vos dates et les jours travaillés creux.',
    errorInvalidDates: 'Veuillez saisir des dates valides.',
    errorEndBeforeStart: 'La date de fin doit être postérieure ou égale au début.',
    errorRangeTooLong: 'Sélectionnez une période de 60 jours maximum pour la vue jour par jour.',
    tierLabels: {
      extreme_red: 'Pic extrême (rouge)',
      peak_orange: 'Forte affluence / salon',
      makeup_workday_bonus: 'Week-end travaillé (creux)',
      shoulder_green: 'Période normale / idéale',
    },
    verdictSummary: {
      extreme_red: {
        title: 'Chevauche un pic extrême (Nouvel An chinois / 1er mai / Semaine d’or)',
        body: 'Trains 12306 complets dès l’ouverture, quotas stricts aux sites majeurs et hôtels très chers. Décalez si possible.',
      },
      peak_orange: {
        title: 'Inclut un pont, le rush Chunyun/été ou un grand salon commercial',
        body: 'Réservez les 49 sites majeurs et vos trains dès l’ouverture ; anticipez les hôtels durant la Foire de Canton ou la CIIE.',
      },
      makeup_workday_bonus: {
        title: 'Inclut un week-end travaillé de rattrapage — baisse nette d’affluence',
        body: 'Bureaux et écoles étant ouverts, les sites touristiques sont nettement plus calmes qu’un week-end habituel.',
      },
      shoulder_green: {
        title: 'Hors grandes Semaines d’or vérifiées',
        body: 'Aucun chevauchement avec les grands pics nationaux. Consultez les alertes météo régionales ci-dessous.',
      },
    },
    makeupBonusHeading: 'Astuce week-end de rattrapage (调休)',
    makeupBonusInRange: 'Jour(s) travaillé(s) creux dans votre séjour :',
    makeupBonusNearby: 'Jour(s) travaillé(s) creux à moins de 7 jours :',
    tradeFairAlertFmt: 'Pic hôtelier salon : {fair} ({dates}) — réservez tôt et comparez les tarifs finaux.',
    fairNames: { canton_fair: 'Foire de Canton (Guangzhou)', ciie_shanghai: 'CIIE (Shanghai)' },
    unverified2026CircularNote:
      'Note : pour 2026, seuls les congés sourcés (Printemps, Qingming, 1er mai, Fête nationale) sont préchargés ; vérifiez Nouvel An/Bateaux-Dragons/Mi-Automne 2026 sur la circulaire officielle.',
    highAltitudeNonClinicalNote:
      'Rythme en haute altitude (repère voyage non médical) : au-dessus de 2 500 m, montez progressivement en nuitée (≤500 m/j au-delà de 3 000 m), 48 h d’effort léger, hydratation et descente immédiate + urgences Chine 120 si symptômes sévères.',
    dayGridHeading: 'Carte d’affluence jour par jour',
    hazardsHeading: 'Alertes météo et saisonnières pour votre région',
    holidayNames: {
      new_year: 'Jour de l’An',
      spring_festival: 'Fête du Printemps',
      qingming: 'Qingming',
      may_day: 'Fête du Travail (1er mai)',
      dragon_boat: 'Bateaux-Dragons',
      mid_autumn: 'Mi-Automne',
      national_day: 'Semaine d’or (Fête nationale)',
    },
    regionNames: {
      beijing_north: 'Pékin, Xi’an & Chine du Nord',
      shanghai_jiangnan: 'Shanghai, Hangzhou, Suzhou & Jiangnan',
      guangzhou_gba: 'Guangzhou, Shenzhen, HK & Xiamen (Côte Sud)',
      chengdu_chongqing: 'Chengdu, Chongqing & Wuhan',
      yunnan_guizhou: 'Yunnan, Guizhou & Guilin',
      harbin_northeast: 'Harbin, Changbai & Nord-Est',
      high_altitude_west: 'Lhassa, Shangri-La & Jiuzhaigou (Haute altitude)',
      silk_road_northwest: 'Dunhuang, Turpan & Route de la Soie',
    },
    hazardLabels: {
      prime_window: 'Fenêtre idéale (climat doux et ciel dégagé)',
      spring_dust: 'Poussières/tempêtes de sable au Nord (mars–mai, 1–2 j)',
      meiyu_rain: 'Pluies de prunes Meiyu du Yangtsé (juin–juil., prévoir musées)',
      typhoon_coast: 'Saison des typhons côte Sud/Est (juil.–sept., surveiller trains/ferries)',
      extreme_heat_40c: 'Chaleur extrême 38–40 °C+ — visites extérieures tôt le matin ou en soirée',
      extreme_cold_subzero: 'Froid extrême −20 à −30 °C (Harbin) — couches thermiques, téléphone au chaud',
      unheated_damp_winter: 'Sud de la ligne Qinling-Huaihe : sans chauffage central — vérifier le chauffage de l’hôtel',
      high_altitude_pacing: 'Haute altitude (>2 500 m) : acclimatation graduelle (non médical ; urgences 120)',
      summer_school_crowds: 'Vacances scolaires d’été (mi-juil.–fin août) : forte demande musées',
      muddy_thaw: 'Dégel de début de printemps dans le Nord-Est',
      tibet_summer_flood: 'Saison des crues au Tibet — vérifier l’état de tout le corridor routier',
      central_heating_offpeak: 'Chauffage central intérieur et sites historiques calmes hors Printemps',
    },
    monthShorts: ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin', 'Juil', 'Août', 'Sep', 'Oct', 'Nov', 'Déc'],
    comfortLabels: { prime: 'Idéal', caution: 'Prudence', extreme: 'Alerte' },
    scheduleTableHeading: 'Jours fériés officiels 2026–2027 et week-ends travaillés',
    scheduleTableHeaders: ['Fête', 'Dates vérifiées 2026', 'Dates vérifiées 2027 (7 fêtes)', 'Affluence'],
    check2026CircularCell: 'Voir circulaire officielle 2026',
    makeupLabel: 'Rattrapage',
    matrixTableHeading: 'Matrice météo 12 mois × 8 régions',
    matrixRegionCol: 'Région',
    disclaimerHeading: 'Avertissement calendrier & météo',
    disclaimerBody:
      'Compilé strictement à partir des circulaires officielles synchronisées dans le jeu de données ouvert Go2China. Conseils altitude/météo purement informatifs (urgences Chine : 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        'Beijing Haidian Gov (EN) : jours fériés 2026',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        'Beijing Gov (EN) : jours fériés 2027',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        'Circulaire Conseil d’État : calendrier 2027',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        'NDRC : pic de déplacements Chunyun 2027',
    },
    relatedHeading: 'Prêt à réserver vos billets ou planifier votre itinéraire ?',
    relatedDesc: 'Combinez votre créneau calme avec le calendrier des 49 attractions ou le planificateur.',
    relatedPlanBtn: 'Ouvrir le planificateur',
    relatedTicketsBtn: 'Calendrier des 49 attractions',
    faqs: [
      {
        q: 'Quelles semaines sont les plus saturées en Chine en 2026–2027 ?',
        a: 'La Fête du Printemps (15–23 fév. 2026 et 5–13 fév. 2027), le 1er mai (1–5 mai) et la Semaine d’or (1–7 octobre).',
      },
      {
        q: 'Pourquoi les week-ends de rattrapage (调休) sont-ils avantageux ?',
        a: 'Ces samedis/dimanches ouvrés (ex. 09/05/2026, 10/10/2026, 08/05/2027, 09/10/2027) ramènent les résidents au travail et font chuter l’affluence.',
      },
      {
        q: 'Quelle est la meilleure période globale pour visiter la Chine ?',
        a: 'Mi-septembre à mi-novembre (hors 1–7 oct.) et avril–mai (hors 1–5 mai).',
      },
      {
        q: 'Pourquoi la ligne de chauffage Qinling–Huaihe compte-t-elle en hiver ?',
        a: 'Le Nord dispose du chauffage central, alors que Shanghai, Hangzhou ou Chengdu dépendent de la climatisation réversible des hôtels.',
      },
    ],
  },
  es: {
    seoTitle: 'Festivos en China, mapa de aglomeraciones y clima (2026–2027) — Go2China',
    seoDesc:
      'Consulta los festivos oficiales de China 2026–2027 (Año Nuevo Chino, 1 de mayo, Semana Dorada), fines de semana laborables tranquilos y alertas climáticas por región.',
    eyebrow: 'Festivos 2026–2027 y clima regional · Verificado',
    heading: 'Festivos en China, mapa de aglomeraciones y clima (2026–2027)',
    answerFirst:
      'Evita los tres picos extremos de China: Fiesta de la Primavera (15–23 feb. 2026 y 5–13 feb. 2027 en los 40 días de Chunyun), 1 de mayo (1–5 mayo) y Semana Dorada (1–7 oct.). Los fines de semana laborables de ajuste posteriores (ej. 09/05/2026, 10/10/2026, 08/05/2027, 09/10/2027) reducen drásticamente las colas.',
    lastVerifiedLabel: 'Calendario verificado',
    startDateLabel: 'Fecha de inicio (2026–2027)',
    endDateLabel: 'Fecha de regreso (máx. 60 días)',
    regionLabel: 'Región de destino (alertas de clima y ferias)',
    checkBtn: 'Analizar afluencia y clima',
    exportIcsBtn: 'Exportar recordatorio (.ics)',
    icsHint: 'Genera un .ics local con el resumen de tus fechas y días de ajuste tranquilos.',
    errorInvalidDates: 'Introduce fechas válidas de inicio y fin.',
    errorEndBeforeStart: 'La fecha de regreso debe ser igual o posterior al inicio.',
    errorRangeTooLong: 'Selecciona un rango de hasta 60 días para ver el mapa diario.',
    tierLabels: {
      extreme_red: 'Pico extremo (rojo)',
      peak_orange: 'Afluencia alta / feria',
      makeup_workday_bonus: 'Fin de semana laborable (tranquilo)',
      shoulder_green: 'Temporada normal / favorable',
    },
    verdictSummary: {
      extreme_red: {
        title: 'Coincide con un pico extremo (Primavera / 1 de mayo / Semana Dorada)',
        body: 'Trenes 12306 agotados al minuto, controles de aforo y hoteles disparados. Mueve fechas si es posible.',
      },
      peak_orange: {
        title: 'Incluye puente, pico Chunyun/verano o gran feria comercial',
        body: 'Reserva las 49 atracciones y trenes al abrir venta; en Feria de Cantón o CIIE reserva hotel con mucha antelación.',
      },
      makeup_workday_bonus: {
        title: 'Coincide con fin de semana laborable de ajuste — caída fuerte de colas',
        body: 'Oficinas y escuelas abren ese día, reduciendo la congestión en monumentos.',
      },
      shoulder_green: {
        title: 'Libre de las grandes Semanas Doradas verificadas',
        body: 'Sin solapamiento con picos nacionales extremos. Revisa abajo las alertas climáticas de tu región.',
      },
    },
    makeupBonusHeading: 'Ventaja de días laborables de ajuste (调休)',
    makeupBonusInRange: 'Día(s) laborable(s) tranquilo(s) en tu viaje:',
    makeupBonusNearby: 'Día(s) laborable(s) en un margen de 7 días:',
    tradeFairAlertFmt: 'Subida hotelera por feria: {fair} ({dates}) — compara precios finales y reserva pronto.',
    fairNames: { canton_fair: 'Feria de Cantón (Guangzhou)', ciie_shanghai: 'CIIE (Shanghái)' },
    unverified2026CircularNote:
      'Nota: para 2026 solo se cargan festivos verificados en fuentes (Primavera, Qingming, 1 de mayo, Día Nacional); confirma Año Nuevo/Bote del Dragón/Medio Otoño 2026 en la circular oficial.',
    highAltitudeNonClinicalNote:
      'Ritmo en gran altitud (referencia no médica): por encima de 2.500 m asciende gradualmente al dormir (≤500 m/día sobre 3.000 m), 48 h suaves, hidratación y descenso inmediato + emergencias China 120 ante síntomas graves.',
    dayGridHeading: 'Mapa diario de aglomeraciones',
    hazardsHeading: 'Alertas climáticas y estacionales para tu región',
    holidayNames: {
      new_year: 'Año Nuevo',
      spring_festival: 'Fiesta de la Primavera',
      qingming: 'Qingming',
      may_day: 'Día del Trabajo (1 de mayo)',
      dragon_boat: 'Bote del Dragón',
      mid_autumn: 'Medio Otoño',
      national_day: 'Semana Dorada (Día Nacional)',
    },
    regionNames: {
      beijing_north: 'Pekín, Xi’an y Norte de China',
      shanghai_jiangnan: 'Shanghái, Hangzhou, Suzhou y Jiangnan',
      guangzhou_gba: 'Guangzhou, Shenzhen, HK y Xiamen',
      chengdu_chongqing: 'Chengdu, Chongqing y Wuhan',
      yunnan_guizhou: 'Yunnan, Guizhou y Guilin',
      harbin_northeast: 'Harbin, Changbai y Noreste',
      high_altitude_west: 'Lhasa, Shangri-La y Jiuzhaigou (Alta montaña)',
      silk_road_northwest: 'Dunhuang, Turpan y Ruta de la Seda',
    },
    hazardLabels: {
      prime_window: 'Ventana óptima (clima templado y cielos claros)',
      spring_dust: 'Polvo/tormentas de arena en el norte (mar.–may., 1–2 días)',
      meiyu_rain: 'Lluvias Meiyu del Yangtsé (jun.–jul., plan B de museos)',
      typhoon_coast: 'Temporada de tifones costa sur/este (jul.–sep., vigilar trenes/ferris)',
      extreme_heat_40c: 'Calor extremo 38–40 °C+ — visita exteriores temprano o al atardecer',
      extreme_cold_subzero: 'Frío extremo −20 a −30 °C (Harbin) — capas térmicas y móvil en bolsillo interior',
      unheated_damp_winter: 'Sur de Qinling-Huaihe sin calefacción central — confirma climatización del hotel',
      high_altitude_pacing: 'Gran altitud (>2.500 m): ascenso gradual (no médico; emergencias 120)',
      summer_school_crowds: 'Vacaciones escolares de verano (mid jul.–fin ago.): alta demanda en museos',
      muddy_thaw: 'Deshielo de principios de primavera en el Noreste',
      tibet_summer_flood: 'Temporada de lluvias/crecidas en Tíbet — revisa toda la ruta',
      central_heating_offpeak: 'Calefacción central interior y menos público fuera de Primavera',
    },
    monthShorts: ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'],
    comfortLabels: { prime: 'Óptimo', caution: 'Cautela', extreme: 'Alerta' },
    scheduleTableHeading: 'Festivos oficiales 2026–2027 y días de ajuste',
    scheduleTableHeaders: ['Festivo', '2026 verificado', '2027 completo (7 festivos)', 'Afluencia'],
    check2026CircularCell: 'Ver circular oficial 2026',
    makeupLabel: 'Laborable ajuste',
    matrixTableHeading: 'Mapa climático 12 meses × 8 regiones',
    matrixRegionCol: 'Región',
    disclaimerHeading: 'Aviso de calendario y clima',
    disclaimerBody:
      'Basado en comunicados oficiales sincronizados en el dataset abierto de Go2China. Notas de clima y altitud solo orientativas (no consejo médico; emergencias: 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        'Beijing Haidian Gov (EN): festivos 2026',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        'Beijing Gov (EN): festivos 2027',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        'Circular Consejo de Estado: festivos 2027',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        'NDRC: aviso Chunyun 2027',
    },
    relatedHeading: '¿Listo para reservar entradas o trazar tu ruta?',
    relatedDesc: 'Combina tus fechas tranquilas con el calendario de 49 atracciones o el planificador.',
    relatedPlanBtn: 'Abrir planificador de ruta',
    relatedTicketsBtn: 'Calendario de 49 atracciones',
    faqs: [
      {
        q: '¿Qué semanas son las más concurridas en China en 2026–2027?',
        a: 'Fiesta de la Primavera (15–23 feb. 2026 y 5–13 feb. 2027), 1 de mayo (1–5 mayo) y Semana Dorada (1–7 octubre).',
      },
      {
        q: '¿Qué es un fin de semana laborable de ajuste (调休) en China?',
        a: 'Sábados o domingos convertidos en laborables tras puentes (ej. 09/05/2026, 10/10/2026, 08/05/2027, 09/10/2027), donde la afluencia turística cae drásticamente.',
      },
      {
        q: '¿Cuál es la mejor época general para viajar a China?',
        a: 'Mediados de septiembre a mediados de noviembre (evitando 1–7 oct.) y abril–mayo (evitando 1–5 mayo).',
      },
      {
        q: '¿Por qué importa la línea de calefacción Qinling–Huaihe en invierno?',
        a: 'El norte tiene calefacción central municipal, mientras que Shanghái, Hangzhou o Chengdu dependen del aire acondicionado del hotel.',
      },
    ],
  },
  ru: {
    seoTitle: 'Праздники Китая, карта загруженности и погоды (2026–2027) — Go2China',
    seoDesc:
      'Проверьте официальные праздники Китая 2026–2027 (Китайский Новый год, 1 мая, Золотая неделя), рабочие выходные с низким потоком туристов и климатические риски по регионам.',
    eyebrow: 'Официальные праздники 2026–2027 и климат · Проверено',
    heading: 'Праздники Китая, тепловая карта загруженности и погоды (2026–2027)',
    answerFirst:
      'Избегайте трёх экстремальных пиков в Китае: Праздник Весны (15–23 февр. 2026 и 5–13 февр. 2027 в период 40-дневного Чуньюня), 1 мая (1–5 мая) и Золотая неделя (1–7 окт.). Рабочие выходные после праздников (09.05.2026, 10.10.2026, 08.05.2027, 09.10.2027) дают резкий спад очередей.',
    lastVerifiedLabel: 'Календарь проверен',
    startDateLabel: 'Дата начала поездки (2026–2027)',
    endDateLabel: 'Дата окончания (макс. 60 дней)',
    regionLabel: 'Регион поездки (климат и выставки)',
    checkBtn: 'Проверить загрузку и климат',
    exportIcsBtn: 'Скачать памятку (.ics)',
    icsHint: 'Локальный .ics-файл с обзором выбранных дат и ближайших рабочих выходных.',
    errorInvalidDates: 'Введите корректные даты начала и окончания.',
    errorEndBeforeStart: 'Дата окончания не может быть раньше начала.',
    errorRangeTooLong: 'Выберите период не более 60 дней для подневной карты.',
    tierLabels: {
      extreme_red: 'Экстремальный пик',
      peak_orange: 'Повышенная загрузка / выставка',
      makeup_workday_bonus: 'Рабочий выходной (спад толп)',
      shoulder_green: 'Обычный / спокойный период',
    },
    verdictSummary: {
      extreme_red: {
        title: 'Попадает на экстремальный пик (Праздник Весны / 1 мая / Золотая неделя)',
        body: 'Билеты 12306 раскупаются мгновенно, возможны лимиты входа в парки и рост цен на отели. По возможности сместите даты.',
      },
      peak_orange: {
        title: 'Совпадает с коротким праздником, Чуньюнем/летом или крупной выставкой',
        body: 'Бронируйте 49 объектов и поезда в момент открытия продаж; в даты Кантонской ярмарки или CIIE бронируйте отель заранее.',
      },
      makeup_workday_bonus: {
        title: 'Попадает на рабочий выходной — резкий спад туристов',
        body: 'Офисы и школы работают, поэтому очереди на главных объектах заметно ниже обычных выходных.',
      },
      shoulder_green: {
        title: 'Без пересечения с главными Золотыми неделями',
        body: 'Экстремальных национальных праздников в выбранные даты нет. Проверьте сезонные риски региона ниже.',
      },
    },
    makeupBonusHeading: 'Бонус рабочих выходных (调休)',
    makeupBonusInRange: 'Рабочие выходные внутри поездки (спад очередей):',
    makeupBonusNearby: 'Ближайшие рабочие выходные (±7 дней):',
    tradeFairAlertFmt: 'Пик отелей из-за выставки: {fair} ({dates}) — бронируйте заранее.',
    fairNames: { canton_fair: 'Кантонская ярмарка (Гуанчжоу)', ciie_shanghai: 'CIIE (Шанхай)' },
    unverified2026CircularNote:
      'Примечание: на 2026 год включены только подтверждённые в источниках периоды (Весна, Цинмин, 1 мая, День образования КНР); остальные даты 2026 г. сверьте по циркуляру Госсовета.',
    highAltitudeNonClinicalNote:
      'Темп в высокогорье (не медицинская рекомендация): выше 2 500 м набирайте высоту ночёвки постепенно (≤500 м/день выше 3 000 м), 48 ч без перегрузок, вода, а при тяжёлых симптомах — немедленный спуск и скорая Китая 120.',
    dayGridHeading: 'Подневная тепловая карта',
    hazardsHeading: 'Сезонные и климатические предупреждения по региону',
    holidayNames: {
      new_year: 'Новый год',
      spring_festival: 'Праздник Весны (CNY)',
      qingming: 'Цинмин',
      may_day: 'День труда (1 мая)',
      dragon_boat: 'Драконьи лодки',
      mid_autumn: 'Праздник середины осени',
      national_day: 'Золотая неделя (День КНР)',
    },
    regionNames: {
      beijing_north: 'Пекин, Сиань и Северный Китай',
      shanghai_jiangnan: 'Шанхай, Ханчжоу, Сучжоу и Цзяннань',
      guangzhou_gba: 'Гуанчжоу, Шэньчжэнь, Гонконг и Сямэнь',
      chengdu_chongqing: 'Чэнду, Чунцин и Ухань',
      yunnan_guizhou: 'Юньнань, Гуйчжоу и Гуйлинь',
      harbin_northeast: 'Харбин, Чанбайшань и Северо-Восток',
      high_altitude_west: 'Лхаса, Шангри-Ла и Цзючжайгоу (Высокогорье)',
      silk_road_northwest: 'Дуньхуан, Турфан и Шёлковый путь',
    },
    hazardLabels: {
      prime_window: 'Оптимальное погодное окно',
      spring_dust: 'Весенние пыльные бури на Севере (март–май, обычно 1–2 дня)',
      meiyu_rain: 'Сезон сливовых дождей Мэйюй (июнь–июль, берите план Б в музеях)',
      typhoon_coast: 'Сезон тайфунов на побережье (июль–сент., следите за отменами поездов/паромов)',
      extreme_heat_40c: 'Жара 38–40 °C+ и влажность — гуляйте рано утром и вечером',
      extreme_cold_subzero: 'Морозы −20…−30 °C (Харбин) — термослои, телефон во внутреннем кармане',
      unheated_damp_winter: 'Южнее Циньлин–Хуайхэ нет центрального отопления — проверяйте обогрев отеля',
      high_altitude_pacing: 'Высокогорье (>2 500 м): плавная адаптация (не медсовет; скорая 120)',
      summer_school_crowds: 'Летние школьные каникулы (сер. июля – кон. авг.): высокий спрос на музеи',
      muddy_thaw: 'Весенняя распутица на Северо-Востоке',
      tibet_summer_flood: 'Летний сезон паводков в Тибете — проверяйте всю трассу',
      central_heating_offpeak: 'Центральное отопление и спокойный низкий сезон вне Праздника Весны',
    },
    monthShorts: ['Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек'],
    comfortLabels: { prime: 'Лучше', caution: 'Вним.', extreme: 'Риск' },
    scheduleTableHeading: 'Официальные праздники 2026–2027 и рабочие переносы',
    scheduleTableHeaders: ['Праздник', 'Подтверждено 2026', 'Все 7 праздников 2027', 'Нагрузка'],
    check2026CircularCell: 'См. циркуляр Госсовета 2026',
    makeupLabel: 'Рабочие дни',
    matrixTableHeading: 'Климатическая матрица 12 месяцев × 8 регионов',
    matrixRegionCol: 'Регион',
    disclaimerHeading: 'Справочное уведомление',
    disclaimerBody:
      'Собрано из официальных уведомлений открытого датасета Go2China. Рекомендации по высоте и погоде носят информационный характер (скорая помощь в Китае: 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        'Beijing Haidian Gov (EN): праздники 2026',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        'Beijing Gov (EN): праздники 2027',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        'Циркуляр Госсовета: график 2027',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        'NDRC: транспортный пик Чуньюнь 2027',
    },
    relatedHeading: 'Выбрали спокойные даты? Забронируйте билеты заранее',
    relatedDesc: 'Откройте календарь 49 достопримечательностей или планировщик маршрута.',
    relatedPlanBtn: 'Открыть планировщик',
    relatedTicketsBtn: 'Календарь 49 объектов',
    faqs: [
      {
        q: 'Какие недели 2026–2027 самые перегруженные в Китае?',
        a: 'Праздник Весны (15–23 февр. 2026 и 5–13 февр. 2027), 1 мая (1–5 мая) и Золотая неделя (1–7 октября).',
      },
      {
        q: 'Чем полезны «рабочие выходные» (调休) для туристов?',
        a: 'В перенесённые рабочие субботы/воскресенья (09.05.2026, 10.10.2026, 08.05.2027, 09.10.2027) местные жители на работе, и очереди резко падают.',
      },
      {
        q: 'Когда лучше всего ехать в Китай по погоде?',
        a: 'С середины сентября до середины ноября (кроме 1–7 окт.) и в апреле–мае (кроме 1–5 мая).',
      },
      {
        q: 'Зачем учитывать линию отопления Циньлин–Хуайхэ зимой?',
        a: 'На севере (Пекин, Сиань) есть центральное отопление, а в Шанхае, Ханчжоу и Чэнду — нет, поэтому важно уточнять обогрев номера.',
      },
    ],
  },
  de: {
    seoTitle: 'China Feiertage, Besucher-Heatmap & Wetterplaner (2026–2027) — Go2China',
    seoDesc:
      'Prüfen Sie offizielle China-Feiertage 2026–2027 (Frühlingsfest, 1. Mai, Golden Week), ruhige Nachhol-Arbeitstage sowie regionale Monsun-, Hitze- und Kältewarnungen.',
    eyebrow: 'Offizielle Feiertage 2026–2027 & Klimamatrix · Geprüft',
    heading: 'China Feiertage, Besucher-Heatmap & Wetterplaner (2026–2027)',
    answerFirst:
      'Meiden Sie Chinas drei extreme Reise-Spitzen: Frühlingsfest (15.–23.02.2026 & 05.–13.02.2027 inkl. 40-Tage-Chunyun), Tag der Arbeit (1.–5. Mai) und Golden Week (1.–7. Okt.). Nachhol-Arbeitstage direkt danach (z. B. 09.05.2026, 10.10.2026, 08.05.2027, 09.10.2027) senken die Besucherzahlen deutlich.',
    lastVerifiedLabel: 'Stand geprüft am',
    startDateLabel: 'Reisebeginn (2026–2027)',
    endDateLabel: 'Reiseende (max. 60 Tage)',
    regionLabel: 'Zielregion (für Wetter- & Messewarnungen)',
    checkBtn: 'Andrang & Klima prüfen',
    exportIcsBtn: 'Planungshinweis exportieren (.ics)',
    icsHint: 'Erzeugt lokal eine .ics-Erinnerung mit Ihrem Zeitraum und ruhigen Nachholtagen.',
    errorInvalidDates: 'Bitte gültiges Start- und Enddatum angeben.',
    errorEndBeforeStart: 'Das Enddatum muss am oder nach dem Startdatum liegen.',
    errorRangeTooLong: 'Für die Tages-Heatmap bitte maximal 60 Tage wählen.',
    tierLabels: {
      extreme_red: 'Extremer Andrang',
      peak_orange: 'Erhöhte Auslastung / Messe',
      makeup_workday_bonus: 'Nachhol-Arbeitstag (ruhiger)',
      shoulder_green: 'Normal / gute Reisezeit',
    },
    verdictSummary: {
      extreme_red: {
        title: 'Überschneidung mit extremer Golden Week / Frühlingsfest-Spitze',
        body: '12306-Züge sofort ausverkauft, strenge Einlasskontingente und hohe Hotelpreise. Wenn möglich verschieben.',
      },
      peak_orange: {
        title: 'Enthält Kurzfeiertag, Chunyun/Sommerferien oder Großmesse',
        body: 'Top-49-Attraktionen & Züge punktgenau buchen; während Canton Fair oder CIIE früh Hotel sichern.',
      },
      makeup_workday_bonus: {
        title: 'Trifft auf einen Nachhol-Arbeitstag am Wochenende — spürbar ruhiger',
        body: 'Büros und Schulen haben regulär geöffnet, weshalb Sehenswürdigkeiten leerer sind als an normalen Wochenenden.',
      },
      shoulder_green: {
        title: 'Frei von großen geprüften Golden Weeks',
        body: 'Keine Überschneidung mit extremen Feiertagsspitzen. Prüfen Sie unten die regionalen Klimahinweise.',
      },
    },
    makeupBonusHeading: 'Nachhol-Arbeitstag-Vorteil (调休)',
    makeupBonusInRange: 'Ruhige(r) Nachhol-Arbeitstag(e) in Ihrer Reise:',
    makeupBonusNearby: 'Nachhol-Arbeitstag(e) im 7-Tage-Umfeld:',
    tradeFairAlertFmt: 'Messe-Hotelspitze: {fair} ({dates}) — frühzeitig buchen und Endpreise vergleichen.',
    fairNames: { canton_fair: 'Canton Fair (Guangzhou)', ciie_shanghai: 'CIIE (Shanghai)' },
    unverified2026CircularNote:
      'Hinweis: Für 2026 sind nur quellenbelegte Feiertage (Frühlingsfest, Qingming, 1. Mai, Nationalfeiertag) geladen; prüfen Sie Neujahr/Drachenboot/Mittherbst 2026 im offiziellen Rundschreiben.',
    highAltitudeNonClinicalNote:
      'Höhen-Tempo-Hinweis (keine medizinische Beratung): Ab 2.500 m sind Höhenbeschwerden möglich. Über 3.000 m Schlafhöhe langsam steigern (≤500 m/Tag), 48h schonen, viel trinken; bei schweren Symptomen sofort absteigen & Notruf China 120.',
    dayGridHeading: 'Tagesgenaue Besucher-Heatmap',
    hazardsHeading: 'Regionale Wetter- & Saisonhinweise für Ihre Reisemonate',
    holidayNames: {
      new_year: 'Neujahr',
      spring_festival: 'Frühlingsfest',
      qingming: 'Qingming-Fest',
      may_day: 'Tag der Arbeit',
      dragon_boat: 'Drachenbootfest',
      mid_autumn: 'Mittherbstfest',
      national_day: 'Golden Week (Nationalfeiertag)',
    },
    regionNames: {
      beijing_north: 'Peking, Xi’an & Nordchina',
      shanghai_jiangnan: 'Shanghai, Hangzhou, Suzhou & Jiangnan',
      guangzhou_gba: 'Guangzhou, Shenzhen, HK & Xiamen',
      chengdu_chongqing: 'Chengdu, Chongqing & Wuhan',
      yunnan_guizhou: 'Yunnan, Guizhou & Guilin',
      harbin_northeast: 'Harbin, Changbai & Nordostchina',
      high_altitude_west: 'Lhasa, Shangri-La & Jiuzhaigou (Hochland)',
      silk_road_northwest: 'Dunhuang, Turpan & Seidenstraße',
    },
    hazardLabels: {
      prime_window: 'Ideales Reisefenster (mildes Wetter)',
      spring_dust: 'Sand-/Staubwinde im Norden (März–Mai, meist 1–2 Tage)',
      meiyu_rain: 'Jangtse-Pflaumenregen Meiyu (Juni–Juli, Indoor-Alternativen planen)',
      typhoon_coast: 'Taifunsaison Süd-/Ostküste (Juli–Sept., Bahn-/Fährausfälle beachten)',
      extreme_heat_40c: 'Extreme Hitze 38–40 °C+ — Außenbesichtigungen früh/abends',
      extreme_cold_subzero: 'Extreme Kälte −20 bis −30 °C (Harbin) — Thermoschichten & Handy warm halten',
      unheated_damp_winter: 'Südlich der Qinling-Huaihe-Linie ohne Zentralheizung — Hotelheizung prüfen',
      high_altitude_pacing: 'Hochlage (>2.500 m): langsame Akklimatisierung (kein med. Rat; Notruf 120)',
      summer_school_crowds: 'Sommerferien (Mitte Juli – Ende Aug.): hoher Andrang in Museen',
      muddy_thaw: 'Frühlings-Tauwetter im Nordosten',
      tibet_summer_flood: 'Sommer-Hochwasserzeit in Tibet — gesamte Straßenroute prüfen',
      central_heating_offpeak: 'Zentralheizung innen & ruhige Nebensaison außerhalb des Frühlingsfests',
    },
    monthShorts: ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez'],
    comfortLabels: { prime: 'Ideal', caution: 'Hinweis', extreme: 'Warnung' },
    scheduleTableHeading: 'Offizielle China-Feiertage 2026–2027 & Nachhol-Arbeitstage',
    scheduleTableHeaders: ['Feiertag', '2026 geprüft', '2027 alle 7 Feiertage', 'Andrang'],
    check2026CircularCell: 'Offizielles 2026-Rundschreiben prüfen',
    makeupLabel: 'Nachholtag(e)',
    matrixTableHeading: '12-Monats- × 8-Regionen-Klimamatrix',
    matrixRegionCol: 'Region',
    disclaimerHeading: 'Kalender- & Klimahinweis',
    disclaimerBody:
      'Zusammengestellt aus offiziellen Quellen im Go2China Open Dataset. Höhen- und Wetterhinweise sind allgemeine Reiseinformationen (kein ärztlicher Rat; Notruf China: 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        'Beijing Haidian Gov (EN): Feiertage 2026',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        'Beijing Gov (EN): Feiertage 2027',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        'Staatsrat-Rundschreiben: Feiertage 2027',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        'NDRC: Chunyun-Reisewelle 2027',
    },
    relatedHeading: 'Ruhige Daten gewählt? Jetzt Tickets oder Route planen',
    relatedDesc: 'Nutzen Sie den Top-49-Ticketkalender oder den China-Reiseplaner.',
    relatedPlanBtn: 'Reiseplaner öffnen',
    relatedTicketsBtn: 'Top-49-Ticketkalender öffnen',
    faqs: [
      {
        q: 'Welche Wochen sind 2026–2027 in China am vollsten?',
        a: 'Frühlingsfest (15.–23.02.2026 & 05.–13.02.2027), 1. Mai (1.–5. Mai) und Nationalfeiertag Golden Week (1.–7. Oktober).',
      },
      {
        q: 'Warum sind chinesische Nachhol-Arbeitstage (调休) ein Reisetipp?',
        a: 'An diesen offiziellen Arbeitstagen am Wochenende (z. B. 09.05.2026, 10.10.2026, 08.05.2027, 09.10.2027) arbeiten Einheimische regulär, sodass Attraktionen deutlich ruhiger sind.',
      },
      {
        q: 'Wann ist die beste Reisezeit für China?',
        a: 'Mitte September bis Mitte November (ohne 1.–7. Okt.) sowie April bis Mai (ohne 1.–5. Mai).',
      },
      {
        q: 'Warum ist die Qinling-Huaihe-Heizgrenze im Winter wichtig?',
        a: 'Nördliche Städte haben Zentralheizung, während Shanghai, Hangzhou und Chengdu auf Klimaanlagen im Hotel angewiesen sind.',
      },
    ],
  },
  ar: {
    seoTitle: 'العطلات الرسمية في الصين وخريطة الازدحام والطقس (2026–2027) — Go2China',
    seoDesc:
      'تحقق من عطلات الصين الرسمية 2026–2027 (عيد الربيع، عيد العمال، الأسبوع الذهبي)، وأيام التعويض الهادئة، وتنبيهات الأمطار والأعاصير والحرارة والبرد حسب المنطقة.',
    eyebrow: 'عطلات 2026–2027 ومصفوفة الطقس · موثّق',
    heading: 'العطلات الرسمية في الصين وخريطة الازدحام والطقس (2026–2027)',
    answerFirst:
      'تجنّب ثلاث ذرى ازدحام قصوى في الصين: عيد الربيع (15–23 فبراير 2026 و5–13 فبراير 2027 ضمن موسم تشونيون 40 يوماً)، وعيد العمال (1–5 مايو)، والأسبوع الذهبي للعيد الوطني (1–7 أكتوبر). أيام العمل التعويضية بعد العطلات (مثل 2026-05-09 و2026-10-10 و2027-05-08 و2027-10-09) تشهد انخفاضاً حاداً في الزحام.',
    lastVerifiedLabel: 'تاريخ التحقق من الجدول',
    startDateLabel: 'تاريخ بداية الرحلة (2026–2027)',
    endDateLabel: 'تاريخ العودة (بحد أقصى 60 يوماً)',
    regionLabel: 'منطقة الوجهة (لتنبيهات الطقس والمعارض)',
    checkBtn: 'تحليل الازدحام والطقس',
    exportIcsBtn: 'تصدير تذكير تخطيط الرحلة (.ics)',
    icsHint: 'يُنشئ ملف .ics محلياً يوضح فترة رحلتك وأيام التعويض الهادئة.',
    errorInvalidDates: 'يرجى إدخال تاريخي بداية ونهاية صالحين.',
    errorEndBeforeStart: 'يجب أن يكون تاريخ العودة مساوياً لتاريخ البداية أو بعده.',
    errorRangeTooLong: 'يرجى اختيار نطاق لا يتجاوز 60 يوماً للعرض اليومي.',
    tierLabels: {
      extreme_red: 'ذروة ازدحام قصوى',
      peak_orange: 'ازدحام مرتفع / معرض',
      makeup_workday_bonus: 'يوم عمل تعويضي (زحام أقل)',
      shoulder_green: 'فترة عادية / مناسبة',
    },
    verdictSummary: {
      extreme_red: {
        title: 'تتداخل رحلتك مع ذروة عطلة وطنية قصوى',
        body: 'تُنفد تذاكر 12306 فور الطرح وتُفرض قيود دخول وترتفع الفنادق. يُنصح بتعديل التواريخ إن أمكن.',
      },
      peak_orange: {
        title: 'تتضمن عطلة قصيرة أو ذروة تشونيون/الصيف أو معرضاً دولياً كبيراً',
        body: 'احجز تذاكر الـ 49 معلماً والقطار فور الفتح، واحجز فندقك مبكراً خلال معرض كانتون أو CIIE.',
      },
      makeup_workday_bonus: {
        title: 'تشمل عطلة نهاية أسبوع تعويضية — فرصة ذهبية لزحام أقل',
        body: 'يعود الموظفون والطلاب للدوام الرسمي، فينخفض الازدحام في المعالم بشكل ملحوظ.',
      },
      shoulder_green: {
        title: 'بعيدة عن الأسابيع الذهبية القصوى الموثّقة',
        body: 'لا يوجد تداخل مع العطلات الوطنية الكبرى. راجع تنبيهات الطقس الإقليمية أدناه.',
      },
    },
    makeupBonusHeading: 'ميزة أيام العمل التعويضية (调休)',
    makeupBonusInRange: 'أيام العمل التعويضية ضمن رحلتك (زحام أقل):',
    makeupBonusNearby: 'أيام عمل تعويضية قريبة خلال 7 أيام:',
    tradeFairAlertFmt: 'ذروة فنادق المعرض: {fair} ({dates}) — احجز مبكراً وقارن السعر النهائي.',
    fairNames: { canton_fair: 'معرض كانتون (قوانغتشو)', ciie_shanghai: 'معرض CIIE (شنغهاي)' },
    unverified2026CircularNote:
      'ملاحظة: لعام 2026 تم تحميل العطلات الموثقة بالمصادر فقط (الربيع، تشينغ مينغ، 1 مايو، العيد الوطني)؛ راجع التعميم الرسمي لعطلات رأس السنة وقوارب التنين ومنتصف الخريف 2026.',
    highAltitudeNonClinicalNote:
      'إرشاد وتيرة المرتفعات (معلومات سفر غير طبية): فوق 2,500 م يُنصح بالتدرج في ارتفاع النوم (≤500 م يومياً فوق 3,000 م)، و48 ساعة نشاط خفيف وشرب الماء، والنزول الفوري والاتصال بالطوارئ الصينية 120 عند أي أعراض شديدة.',
    dayGridHeading: 'خريطة الازدحام اليومية',
    hazardsHeading: 'تنبيهات الطقس والمواسم لأشهر سفرك',
    holidayNames: {
      new_year: 'رأس السنة',
      spring_festival: 'عيد الربيع',
      qingming: 'مهرجان تشينغ مينغ',
      may_day: 'عيد العمال (1 مايو)',
      dragon_boat: 'مهرجان قوارب التنين',
      mid_autumn: 'منتصف الخريف',
      national_day: 'الأسبوع الذهبي للعيد الوطني',
    },
    regionNames: {
      beijing_north: 'بكين وشيآن وشمال الصين',
      shanghai_jiangnan: 'شنغهاي وهانغتشو وسوتشو وجيانغنان',
      guangzhou_gba: 'قوانغتشو وشنتشن وهونغ كونغ وشيامن',
      chengdu_chongqing: 'تشنغدو وتشونغتشينغ وووهان',
      yunnan_guizhou: 'يوننان وقويتشو وقويلين',
      harbin_northeast: 'هاربين وتشانغباي وشمال شرق الصين',
      high_altitude_west: 'لاسا وشانغريلا وجيوتشايقو (المرتفعات الغربية)',
      silk_road_northwest: 'دونهوانغ وتوربان وطريق الحرير',
    },
    hazardLabels: {
      prime_window: 'أفضل نافذة طقس للسياحة',
      spring_dust: 'عواصف غبار ربيعية بالشمال (مارس–مايو، غالباً 1–2 يوم)',
      meiyu_rain: 'موسم أمطار ميو على اليانغتسي (يونيو–يوليو، جهّز بدائل داخلية)',
      typhoon_coast: 'موسم الأعاصير الساحلي (يوليو–سبتمبر، تابع تحذيرات القطارات والعبارات)',
      extreme_heat_40c: 'حرارة شديدة 38–40 مئوية فأكثر — خطط للجولات الخارجية صباحاً أو مساءً',
      extreme_cold_subzero: 'برد قارس −20 إلى −30 مئوية (هاربين) — طبقات حرارية وحفظ الهاتف بدفء',
      unheated_damp_winter: 'جنوب خط تشينلينغ-هوايهي دون تدفئة مركزية — تأكد من تدفئة الفندق شتاءً',
      high_altitude_pacing: 'مرتفعات (>2,500 م): صعود تدريجي (مرجع سفر غير طبي؛ طوارئ 120)',
      summer_school_crowds: 'عطلة المدارس الصيفية (منتصف يوليو – أواخر أغسطس): تنافس شديد على المتاحف',
      muddy_thaw: 'ذوبان الجليد أوائل الربيع في الشمال الشرقي',
      tibet_summer_flood: 'موسم السيول الصيفي في التبت — تحقق من كامل مسار الطريق',
      central_heating_offpeak: 'تدفئة مركزية داخلية وزحام أقل خارج عطلة الربيع',
    },
    monthShorts: ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'],
    comfortLabels: { prime: 'مثالي', caution: 'انتباه', extreme: 'تحذير' },
    scheduleTableHeading: 'جدول عطلات الصين الرسمية وأيام التعويض 2026–2027',
    scheduleTableHeaders: ['العطلة', 'تواريخ 2026 الموثقة', 'جميع عطلات 2027 السبع', 'مستوى الزحام'],
    check2026CircularCell: 'راجع تعميم مجلس الدولة الرسمي 2026',
    makeupLabel: 'أيام عمل تعويضية',
    matrixTableHeading: 'خريطة الطقس لـ 12 شهراً × 8 مناطق',
    matrixRegionCol: 'المنطقة',
    disclaimerHeading: 'تنويه مرجعي للعطلات والطقس',
    disclaimerBody:
      'مُعدّ من الإعلانات الرسمية في مجموعة بيانات Go2China المفتوحة. ملاحظات المرتفعات والطقس للتخطيط العام فقط وليست استشارة طبية (طوارئ الصين: 120).',
    sourceLabels: {
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml':
        'حكومة هايديان بكين (EN): عطلات الصين 2026',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html':
        'حكومة بكين (EN): عطلات الصين 2027',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html':
        'تعميم مجلس الدولة: عطلات 2027 وأيام التعويض',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html':
        'اللجنة الوطنية للتنمية والإصلاح: إشعار تشونيون 2027',
    },
    relatedHeading: 'اخترت تواريخ هادئة؟ ابدأ بتأمين التذاكر أو تخطيط المسار',
    relatedDesc: 'استخدم تقويم حجز أهم 49 معلماً أو مخطط الرحلة في الصين.',
    relatedPlanBtn: 'فتح مخطط الرحلة',
    relatedTicketsBtn: 'تقويم أهم 49 معلماً',
    faqs: [
      {
        q: 'ما أكثر الأسابيع ازدحاماً في الصين خلال 2026–2027؟',
        a: 'عيد الربيع (15–23 فبراير 2026 و5–13 فبراير 2027)، وعيد العمال (1–5 مايو)، والأسبوع الذهبي للعيد الوطني (1–7 أكتوبر).',
      },
      {
        q: 'لماذا تُعد أيام العمل التعويضية (调休) ميزة للمسافرين؟',
        a: 'تتحول عطلات نهاية الأسبوع المجاورة للعطلات (مثل 2026-05-09 و2026-10-10 و2027-05-08 و2027-10-09) إلى أيام عمل رسمية، مما يخفض الزحام في المعالم.',
      },
      {
        q: 'ما أفضل وقت عموماً لزيارة الصين؟',
        a: 'من منتصف سبتمبر إلى منتصف نوفمبر (مع تجنب 1–7 أكتوبر) ومن أبريل إلى مايو (مع تجنب 1–5 مايو).',
      },
      {
        q: 'لماذا يهم خط التدفئة الشتوية عند حجز فنادق شنغهاي وتشنغدو؟',
        a: 'تتوفر التدفئة المركزية في الشمال مثل بكين وشيآن، بينما تعتمد مدن الجنوب على مكيفات الفنادق، لذا تأكد من التدفئة عند السفر شتاءً.',
      },
    ],
  },
};
