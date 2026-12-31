// T09: 9-language i18n dictionary for China 24-Hour Hotel & Police Accommodation Registration Checker.
// Grounded in Exit & Entry Administration Law Articles 39 & 76 + synced NIA/Beijing/Shanghai/GZ/SZ/HZ/CD S1 portals.
// Strict non-legal-advice notice, zero PII upload, pure Simplified Chinese BrightFace show-cards locked LTR.
import type { ToolLocale } from '../guides-types';
import type {
  AccommodationCityKey,
  AccommodationVerdictStatus,
} from '../../lib/accommodation-reg';

export interface AccommodationRegCopy {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  lastVerifiedLabel: string;
  stepStayType: string;
  stayHotel: string;
  stayFriends: string;
  stayPrivateRental: string;
  stepCity: string;
  cityNames: Record<AccommodationCityKey, string>;
  stepArrivalDate: string;
  stepArrivalTime: string;
  stepChangedDoc: string;
  checkBtn: string;
  exportIcsBtn: string;
  icsHint: string;
  deadlineLabel: string;
  homestayAskNote: string;
  reRegisterNote: string;
  verdicts: Record<AccommodationVerdictStatus, { badge: string; title: string; body: string }>;
  portalsHeading: string;
  portalLabels: Record<string, string>;
  docsHeading: string;
  docItems: Record<'passport_entry' | 'host_id' | 'property_or_lease' | 'police_fallback', string>;
  showcardHeading: string;
  showcardDesc: string;
  showcardPoliceLabel: string;
  showcardHostLabel: string;
  tableHeading: string;
  tableHeaders: [string, string, string, string];
  tableRows: Array<[string, string, string, string]>;
  disclaimerHeading: string;
  disclaimerBody: string;
  sourceLabels: Record<string, string>;
  relatedHeading: string;
  relatedDesc: string;
  relatedConciergeBtn: string;
  relatedEmergencyGuideBtn: string;
  faqs: Array<{ q: string; a: string }>;
}

export const ACCOMMODATION_REG_I18N: Record<ToolLocale, AccommodationRegCopy> = {
  en: {
    seoTitle: 'China 24-Hour Police Accommodation Registration Checklist',
    seoDesc:
      'Verify China’s 24-hour foreign accommodation registration rule (Article 39), find official NIA 12367 / Beijing / Shanghai online portals, and export a 24h alert.',
    eyebrow: 'Exit & Entry Law Art. 39 & 76 · Free official portals',
    heading: 'China 24-hour hotel & police accommodation registration checker',
    answerFirst:
      'Under Article 39 of China’s Exit and Entry Administration Law, licensed hotels automatically register foreign guests at check-in, while anyone staying with friends, family, or in private rentals/homestays MUST register within 24 hours of arrival (or risk a warning and fine up to RMB 2,000 under Article 76). Nationwide free online filing is live via NIA s.nia.gov.cn & NIA 12367 alongside Beijing/Shanghai municipal portals.',
    lastVerifiedLabel: 'Rules verified',
    stepStayType: '1. Where are you staying in mainland China?',
    stayHotel: 'Licensed hotel (front desk scans passport at check-in)',
    stayFriends: 'Staying with friends or family (private residence)',
    stayPrivateRental: 'Private apartment rental, serviced flat, or homestay',
    stepCity: '2. City / municipality of this stay',
    cityNames: {
      beijing: 'Beijing',
      shanghai: 'Shanghai',
      guangzhou: 'Guangzhou',
      shenzhen: 'Shenzhen',
      hangzhou: 'Hangzhou',
      chengdu: 'Chengdu',
      other_mainland: 'Other mainland China city',
    },
    stepArrivalDate: '3. Date arriving at this address (optional for 24h .ics deadline)',
    stepArrivalTime: 'Arrival time (Beijing time CST, optional)',
    stepChangedDoc: 'I recently renewed my passport/visa, changed address, or need a registration slip',
    checkBtn: 'Check 24h registration requirement',
    exportIcsBtn: 'Export 24-hour deadline alert (.ics)',
    icsHint: 'Sets a browser-local reminder 6 hours before your statutory 24-hour cutoff (CST UTC+8).',
    deadlineLabel: 'Statutory 24-hour deadline (Beijing time CST)',
    homestayAskNote:
      'Homestay / apartment tip: Ask the operator before arrival whether they register as a licensed hotel. If not, you or the host must file online or at the local police station within 24 hours.',
    reRegisterNote:
      'Re-registration trigger: Changing address, renewing a passport, or obtaining a new visa/residence permit requires updating your registration within 24 hours.',
    verdicts: {
      hotel_auto_registered: {
        badge: 'Hotel auto-registers',
        title: 'Licensed hotel registers you automatically at check-in',
        body: 'Present your original passport at the hotel front desk. Licensed hotels transmit your accommodation registration directly to local public security authorities — no separate police station visit is needed.',
      },
      hotel_request_receipt: {
        badge: 'Hotel auto-registers · Ask for slip',
        title: 'Hotel registers automatically — ask front desk for a registration printout',
        body: 'Your licensed hotel handles statutory filing at check-in, but because you changed documents or need proof (e.g., for visa extension or banking), ask the front desk to print or share your accommodation registration slip.',
      },
      mandatory_24h_register: {
        badge: 'Mandatory within 24 hours',
        title: 'You or your host MUST register within 24 hours of arrival (Art. 39 & 76)',
        body: 'Non-hotel stays require registration within 24 hours via the free official online portal below or in person at the local police station (派出所). Failure to register can lead to a warning and a fine of up to RMB 2,000. If online filing fails, visit the local police station before the 24-hour window expires.',
      },
    },
    portalsHeading: 'Verified FREE official online portals for your city',
    portalLabels: {
      nia_national: 'NIA Nationwide Online Registration Portal (s.nia.gov.cn · Free / NIA 12367)',
      nia_overview: 'NIA English Guide: Online Foreigner Accommodation Registration',
      beijing_psb: 'Beijing PSB Online Accommodation Registration Portal (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: 'Beijing Gov (EN): Online 24-Hour Registration Step-by-Step Guide',
      shanghai_suishenban: 'Shanghai Gov (EN): Suishenban (随申办) & Self-Help Declaration Portal',
      guangzhou_12345: 'Guangzhou Gov 12345: Foreigner Accommodation Registration Guide',
      shenzhen_psq: 'Shenzhen Gov (EN): Online Foreigner Accommodation Guide',
      hangzhou_zheliban: 'Hangzhou Gov: Zheliban (浙里办) Foreigner Registration Guide',
      chengdu_nia: 'NIA Nationwide & Chengdu 12367 Online Filing Notice',
    },
    docsHeading: 'Required document checklist (online or police station fallback)',
    docItems: {
      passport_entry: 'Your original passport bio page + valid visa/entry stamp (or residence permit)',
      host_id: 'Host’s original ID card (身份证) or foreign passport (for first filing at someone else’s home, have the host assist)',
      property_or_lease: 'Property Ownership Certificate (不动产权证 / 房产证) or signed lease contract matching the exact building & unit address',
      police_fallback: 'Offline fallback: If online approval fails near the 24h cutoff, visit the local subdistrict police station (派出所) or call NIA 24/7 hotline 12367',
    },
    showcardHeading: 'Chinese BrightFace show-cards (police desk & hotel / host)',
    showcardDesc: 'Show these pure Simplified Chinese cards directly on your screen — locked LTR for clarity.',
    showcardPoliceLabel: 'At local police station (派出所窗口)',
    showcardHostLabel: 'To hotel front desk or private host (酒店前台 / 房东)',
    tableHeading: '24-hour registration rules by city & stay type (S1 verified)',
    tableHeaders: ['City / Scenario', 'Who files', 'Free official online channel', 'Offline fallback'],
    tableRows: [
      ['Licensed hotel (nationwide)', 'Hotel front desk automatically', 'Automatic hotel PSB network link', 'Request paper/electronic slip at reception if needed'],
      ['Beijing (non-hotel)', 'Guest or host within 24h', 'Beijing PSB portal (zwfw.gaj.beijing.gov.cn) or NIA 12367', 'Local police station (派出所)'],
      ['Shanghai (non-hotel)', 'Guest or host within 24h', 'Suishenban (随申办) International / Self-Help Portal or NIA 12367', 'Local police station (派出所)'],
      ['Guangzhou / Shenzhen / Hangzhou / Chengdu', 'Guest or host within 24h', 'NIA s.nia.gov.cn / 移民局12367 mini-program + municipal portals', 'Local police station (派出所)'],
      ['All other mainland cities', 'Guest or host within 24h', 'Nationwide NIA s.nia.gov.cn & 移民局12367 (live nationwide since 2026-09-21)', 'Local police station (派出所) · Hotline 12367'],
    ],
    disclaimerHeading: 'Informational reference only — not legal or immigration advice',
    disclaimerBody:
      'Summarized from PRC Exit and Entry Administration Law Articles 39 & 76 and official NIA/municipal announcements. This tool does not constitute legal advice. Call the official NIA 24/7 multilingual hotline 12367 or visit your local police station for case-specific guidance.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA (EN): Exit & Entry Law Article 39 — 24-Hour Accommodation Registration',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        'State Council gov.cn (EN): Foreigner Accommodation Registration Guide',
      'https://en.nia.gov.cn/n147413/c196926/content.html':
        'NIA (EN): Nationwide Online Registration & 12367 Services',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        'Shanghai Gov (EN): Online Self-Help Accommodation Declaration',
    },
    relatedHeading: 'Need bilingual help communicating with a landlord or local desk?',
    relatedDesc: 'Submit a remote bilingual request on Go2China Concierge or check all China emergency hotlines.',
    relatedConciergeBtn: 'Open bilingual remote Concierge',
    relatedEmergencyGuideBtn: 'Read China emergency numbers & embassies guide',
    faqs: [
      {
        q: 'Do tourists staying at a hotel in China need to register with the police themselves?',
        a: 'No. Licensed hotels automatically submit foreign guest registration to local police at check-in using your physical passport.',
      },
      {
        q: 'What is the penalty for missing 24-hour registration at a friend’s home or private rental?',
        a: 'Under Articles 39 and 76 of China’s Exit and Entry Administration Law, failure to register within 24 hours can result in a warning and a fine of up to RMB 2,000.',
      },
      {
        q: 'Can I complete China 24-hour accommodation registration online instead of visiting a police station?',
        a: 'Yes. Since 21 September 2026, NIA extended online non-hotel registration nationwide via s.nia.gov.cn and the NIA 12367 app/mini-programs (with the same legal effect as in-person filing), alongside local Beijing and Shanghai portals. If online filing fails, go to the local police station within the 24-hour window.',
      },
      {
        q: 'What if I move from a hotel to a friend’s apartment mid-trip?',
        a: 'Moving from a hotel to a non-hotel address triggers the 24-hour registration requirement at the new private address.',
      },
    ],
  },
  zh: {
    seoTitle: '外籍旅客中国 24 小时住宿登记核验清单与官方线上入口 — Go2China',
    seoDesc:
      '依据《出境入境管理法》第 39、76 条核验酒店自动登记 vs 亲友家/民宿 24 小时强制申报义务，直达国家移民局 12367 与北上广深杭蓉免费官方线上入口，导出 24h 提醒与亮屏沟通卡。',
    eyebrow: '《出境入境管理法》第 39/76 条 · 官方免费入口',
    heading: '酒店 24 小时住宿登记核验清单与官方线上入口速查器',
    answerFirst:
      '依据《出境入境管理法》第 39 条：入住正规旅馆酒店由前台自动联网申报；住在亲友家、租房或非旅馆民宿须在抵住址后 24 小时内由本人或留宿人向公安机关办理登记（第 76 条未登记可处警告并最高 ¥2,000 罚款）。2026-09-21 起国家移民局「移民局 12367」/ s.nia.gov.cn 已全国开通免费线上申报，并与北京、上海等本地平台并行。',
    lastVerifiedLabel: '法规核验日期',
    stepStayType: '1. 您在中国内地的住宿类型',
    stayHotel: '正规旅馆 / 酒店（前台办理入住扫描护照）',
    stayFriends: '借住亲友家中（私人住宅）',
    stayPrivateRental: '短租民宿 / 私人公寓 / 租房',
    stepCity: '2. 所在城市',
    cityNames: {
      beijing: '北京',
      shanghai: '上海',
      guangzhou: '广州',
      shenzhen: '深圳',
      hangzhou: '杭州',
      chengdu: '成都',
      other_mainland: '中国内地其他城市',
    },
    stepArrivalDate: '3. 抵达该住址日期（选填，用于生成 24 小时红线 .ics）',
    stepArrivalTime: '抵达时间（北京时间，选填）',
    stepChangedDoc: '近期换发过新护照/签证、变更住址，或需要纸质/电子登记回执',
    checkBtn: '核验 24 小时住宿登记义务',
    exportIcsBtn: '导出 24 小时截止提醒（.ics）',
    icsHint: '端侧本地生成 .ics，将在法定 24 小时截止前 6 小时发出提醒（北京时间）。',
    deadlineLabel: '法定 24 小时登记截止时刻（北京时间）',
    homestayAskNote:
      '民宿/短租关键提示：入住前先问清经营者是否按旅馆业联网报送；若非旅馆类，须在 24 小时内线上或赴属地派出所申报。',
    reRegisterNote:
      '重登触发提示：变更居住地址、换发新护照或新签证/居留证件，均须于 24 小时内更新登记。',
    verdicts: {
      hotel_auto_registered: {
        badge: '酒店自动联网申报',
        title: '入住正规旅馆酒店，由前台依法自动完成住宿登记',
        body: '办理入住时出示护照原件即可，正规酒店会按《出境入境管理法》第 39 条自动向公安系统报送，您无需另赴派出所。',
      },
      hotel_request_receipt: {
        badge: '酒店自动报送 · 建议索取回执',
        title: '酒店会自动申报——建议向前台索要登记回执留存',
        body: '正规酒店会在入住时联网申报；因您涉及换证或后续办签证延期/银行业务，建议请前台打印或提供电子《境外人员临时住宿登记表》。',
      },
      mandatory_24h_register: {
        badge: '24 小时内必须登记',
        title: '抵住址后 24 小时内必须完成住宿登记（第 39、76 条）',
        body: '非旅馆住宿须在 24 小时内由本人或留宿人通过下方官方免费线上平台或前往属地派出所登记，逾期未办可处警告并最高 ¥2,000 罚款。如线上审核失败，务必在原 24 小时内前往属地派出所兜底。',
      },
    },
    portalsHeading: '当前城市官方免费线上申报入口（S1 核验）',
    portalLabels: {
      nia_national: '国家移民管理局全国统一入口（s.nia.gov.cn / 移民局 12367 免费）',
      nia_overview: '国家移民管理局：外籍人员线上住宿登记官方指引',
      beijing_psb: '北京市公安局网上住宿登记平台（zwfw.gaj.beijing.gov.cn）',
      beijing_guide: '北京市政务网：外籍人员 24 小时线上申报图解指引',
      shanghai_suishenban: '上海市政务网：「随申办」国际版及境外人员自助申报系统',
      guangzhou_12345: '广州 12345 政务指引：境外人员临时住宿登记办理说明',
      shenzhen_psq: '深圳市政务网：境外人员线上住宿登记官方指引',
      hangzhou_zheliban: '杭州市政务网：「浙里办」境外人员住宿登记指引',
      chengdu_nia: '国家移民局全国统一平台及成都 12367 线上登记指引',
    },
    docsHeading: '线上申报 / 派出所线下兜底材料清单',
    docItems: {
      passport_entry: '本人护照原件首页 + 有效签证/免签入境章页（或居留证件）',
      host_id: '留宿人/房东身份证原件（或外籍房东护照；首次借住他人房屋建议请留宿人协助代办核验）',
      property_or_lease: '房屋不动产权证/房产证或正式租房合同（准确核对楼栋房号与管辖派出所）',
      police_fallback: '线下兜底：如线上临近 24 小时未审核通过，立即带原件赴居住地派出所窗口办理，或拨打 24 小时热线 12367',
    },
    showcardHeading: '派出所 / 酒店前台 / 房东中文亮屏大字沟通卡',
    showcardDesc: '可直接将以下简体中文大字出示给工作人员或房东，避免沟通障碍。',
    showcardPoliceLabel: '出示给属地派出所综合窗口',
    showcardHostLabel: '出示给酒店前台或民宿房东',
    tableHeading: '各城市与住宿类型 24 小时登记方式总表',
    tableHeaders: ['城市 / 场景', '登记责任方', '官方免费线上入口', '线下兜底'],
    tableRows: [
      ['正规旅馆酒店（全国）', '酒店前台入住时自动报送', '旅馆业公安联网系统自动申报', '如需回执向前台索取'],
      ['北京（非旅馆）', '本人或留宿人 24 小时内', '北京市公安局网上平台 / 移民局 12367', '居住地属地派出所'],
      ['上海（非旅馆）', '本人或留宿人 24 小时内', '「随申办」国际版 / 境外人员自助系统 / 12367', '居住地属地派出所'],
      ['广州 / 深圳 / 杭州 / 成都', '本人或留宿人 24 小时内', '国家平台 s.nia.gov.cn / 移民局 12367 + 本地政务平台', '居住地属地派出所'],
      ['全国其他内地城市', '本人或留宿人 24 小时内', 's.nia.gov.cn 与移民局 12367（2026-09-21 起全国覆盖）', '属地派出所 · 24h 热线 12367'],
    ],
    disclaimerHeading: '法规信息参考声明（非法律意见）',
    disclaimerBody:
      '本工具依据《中华人民共和国出境入境管理法》第 39、76 条及国家移民管理局与地方政务公开通知整理，仅作信息参考，不构成正式法律意见。具体个案请拨打 12367 或咨询属地派出所。',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        '国家移民管理局：《出境入境管理法》第 39 条 24 小时住宿登记说明',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        '中国政府网：外籍人士在华住宿登记指引',
      'https://en.nia.gov.cn/n147413/c196926/content.html':
        '国家移民管理局：全国线上住宿登记与 12367 服务',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        '上海市政务网：境外人员住宿登记线上自助申报',
    },
    relatedHeading: '需要双语协助联系房东或查阅中国全部紧急电话？',
    relatedDesc: '可通过 Go2China 远程双语礼宾提交协助需求，或收藏中国紧急热线与使馆指南。',
    relatedConciergeBtn: '打开远程双语礼宾',
    relatedEmergencyGuideBtn: '阅读中国紧急电话与使馆指南',
    faqs: [
      {
        q: '住正规酒店还需要自己去派出所做 24 小时住宿登记吗？',
        a: '不需要。正规持证酒店会在办理入住扫描护照时自动联网向公安机关申报住宿登记。',
      },
      {
        q: '住在朋友家或短租民宿不登记有什么后果？',
        a: '依据《出境入境管理法》第 39、76 条，非旅馆住宿未在 24 小时内登记的，可给予警告并可以并处最高人民币 2,000 元罚款。',
      },
      {
        q: '可以完全在线上办理 24 小时住宿登记吗？',
        a: '可以。2026 年 9 月 21 日起国家移民管理局已将非旅馆线上住宿登记推广至全国（s.nia.gov.cn 及「移民局 12367」小程序），与派出所现场办理具有同等效力；若线上提交失败须在原 24 小时内到派出所办结。',
      },
      {
        q: '行程中途从酒店搬去朋友家需要重新登记吗？',
        a: '需要。从旅馆搬入亲友私宅等非旅馆住所，须在入住该地址后 24 小时内完成登记。',
      },
    ],
  },
  ja: {
    seoTitle: '中国24時間宿泊登録チェッカー＆公式オンライン窓口 — Go2China',
    seoDesc:
      '中国出入国管理法第39・76条の外国人24時間宿泊登録義務を宿泊先別に判定。NIA 12367・北京・上海の公式無料窓口リンク、24時間期限.ics、中国語提示カード付き。',
    eyebrow: '出入国管理法第39・76条 · 公式無料窓口',
    heading: '中国24時間ホテル・警察宿泊登録チェッカー＆公式窓口',
    answerFirst:
      '中国出入国管理法第39条により、認可ホテル宿泊時はフロントが自動登録しますが、友人・親族宅や民泊・賃貸に滞在する場合は到着後24時間以内に本人またはホストが登録する必要があります（第76条：警告および最大2,000元罰金）。全国対応のNIA 12367（s.nia.gov.cn）や北京・上海の公式オンライン窓口から無料申請できます。',
    lastVerifiedLabel: 'ルール確認日',
    stepStayType: '1. 中国本土での滞在先タイプ',
    stayHotel: '認可ホテル（チェックイン時にフロントがパスポート登録）',
    stayFriends: '友人・親族の自宅（個人宅）',
    stayPrivateRental: '民泊・サービスアパート・賃貸住宅',
    stepCity: '2. 滞在都市',
    cityNames: {
      beijing: '北京',
      shanghai: '上海',
      guangzhou: '広州',
      shenzhen: '深圳',
      hangzhou: '杭州',
      chengdu: '成都',
      other_mainland: 'その他の中国本土都市',
    },
    stepArrivalDate: '3. 滞在先への到着日（任意・24時間期限.ics作成用）',
    stepArrivalTime: '到着時刻（北京時間 CST・任意）',
    stepChangedDoc: 'パスポート／ビザ更新、住所変更があった、または登録控が必要',
    checkBtn: '24時間登録義務を確認',
    exportIcsBtn: '24時間期限アラート出力（.ics）',
    icsHint: '法定24時間締切の6時間前に通知するローカル.icsを出力します（北京時間）。',
    deadlineLabel: '法定24時間登録締切（北京時間 CST）',
    homestayAskNote:
      '民泊・アパート注意：ホテル扱いで自動届出されるか事前に運営者へ確認してください。非ホテルの場合は24時間以内に手続きが必要です。',
    reRegisterNote: '再登録条件：住所変更や新パスポート・ビザ更新時は24時間以内の再登録が必要です。',
    verdicts: {
      hotel_auto_registered: {
        badge: 'ホテル自動登録',
        title: '認可ホテルがチェックイン時に自動で宿泊登録を行います',
        body: 'フロントでパスポート原本を提示するだけで警察へ自動送信されるため、派出所へ行く必要はありません。',
      },
      hotel_request_receipt: {
        badge: 'ホテル自動登録 · 控えを受領推奨',
        title: 'ホテルが自動登録 — フロントで登録控えの発行を依頼してください',
        body: 'ビザ延長や銀行手続き・書類更新がある場合は、フロントで臨時宿泊登録表の控えを受け取ってください。',
      },
      mandatory_24h_register: {
        badge: '24時間以内に登録必須',
        title: '到着後24時間以内に宿泊登録が必要です（第39・76条）',
        body: 'ホテル以外の滞在は下記公式無料オンライン窓口または管轄派出所での登録が義務です（未登録時は警告および最大2,000元罰金）。オンライン失敗時は24時間以内に派出所へ。',
      },
    },
    portalsHeading: '滞在都市の公式無料オンライン窓口',
    portalLabels: {
      nia_national: 'NIA 全国統一オンライン登録（s.nia.gov.cn / 移民局12367 無料）',
      nia_overview: 'NIA英語ガイド：外国人オンライン宿泊登録',
      beijing_psb: '北京市公安局オンライン宿泊登録（zwfw.gaj.beijing.gov.cn）',
      beijing_guide: '北京市政府（英語）：24時間オンライン登録手順',
      shanghai_suishenban: '上海市政府（英語）：随申辦（Suishenban）セルフ申告',
      guangzhou_12345: '広州12345公式：外国人宿泊登録案内',
      shenzhen_psq: '深圳市政府（英語）：オンライン宿泊登録ガイド',
      hangzhou_zheliban: '杭州市政府：浙里辦（Zheliban）宿泊登録案内',
      chengdu_nia: 'NIA全国統一＆成都12367オンライン登録案内',
    },
    docsHeading: '必要書類チェックリスト（オンライン／派出所窓口）',
    docItems: {
      passport_entry: 'パスポート原本（顔写真ページ＋有効ビザ・入国スタンプ）',
      host_id: 'ホスト・家主の身分証原本（他人宅への初回登録はホストの協力が必要）',
      property_or_lease: '不動産権利証（不動産権証／房産証）または賃貸契約書',
      police_fallback: 'オフライン対応：オンライン失敗時は24時間以内に管轄派出所へ（NIA窓口：12367）',
    },
    showcardHeading: '派出所・ホテル／ホスト向け中国語提示カード',
    showcardDesc: 'そのまま画面を見せて意思疎通できる簡体字中国語カードです。',
    showcardPoliceLabel: '管轄派出所（派出所窓口）で提示',
    showcardHostLabel: 'ホテルフロント・民泊ホストへ提示',
    tableHeading: '都市・滞在別 24時間宿泊登録ルールまとめ',
    tableHeaders: ['都市／区分', '届出主体', '公式無料オンライン窓口', '窓口対応'],
    tableRows: [
      ['認可ホテル（全国）', 'ホテルフロント自動届出', 'ホテル公安ネットワーク自動送信', '必要時はフロントで控え受領'],
      ['北京（ホテル以外）', '本人またはホスト（24h以内）', '北京市公安局ポータル / NIA 12367', '管轄派出所'],
      ['上海（ホテル以外）', '本人またはホスト（24h以内）', '随申辦国際版 / NIA 12367', '管轄派出所'],
      ['広州・深圳・杭州・成都', '本人またはホスト（24h以内）', 's.nia.gov.cn / 12367＋各市公式窓口', '管轄派出所'],
      ['その他中国本土都市', '本人またはホスト（24h以内）', '全国NIA s.nia.gov.cn / 12367（2026-09-21全国対応）', '管轄派出所・12367'],
    ],
    disclaimerHeading: '参考情報のご案内（法的助言ではありません）',
    disclaimerBody:
      '中国出入国管理法第39・76条および公式発表に基づく参考情報です。個別事案はNIA 12367または管轄派出所へご確認ください。',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA（英語）：出入国管理法第39条 24時間宿泊登録',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        '中国政府網（英語）：外国人宿泊登録ガイド',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA（英語）：オンライン登録・12367サービス',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        '上海市政府（英語）：オンラインセルフ宿泊申告',
    },
    relatedHeading: 'ホストとの中国語連絡サポートや緊急連絡先が必要ですか？',
    relatedDesc: 'バイリンガル遠隔コンシェルジュや中国の緊急連絡先ガイドをご利用ください。',
    relatedConciergeBtn: '遠隔バイリンガル・コンシェルジュ',
    relatedEmergencyGuideBtn: '中国の緊急電話番号・大使館ガイド',
    faqs: [
      {
        q: '中国のホテルに泊まる場合も警察へ行く必要がありますか？',
        a: 'いいえ。認可ホテルはチェックイン時にパスポートをスキャンし自動で警察へ登録します。',
      },
      {
        q: '友人宅や民泊で24時間以内に登録しないとどうなりますか？',
        a: '出入国管理法第39・76条により、警告および最大2,000元の罰金対象となる場合があります。',
      },
      {
        q: '派出所に行かずオンラインだけで登録できますか？',
        a: 'はい。2026年9月21日よりNIA 12367（s.nia.gov.cn）が全国展開され、窓口と同等の効力があります。失敗時は24時間以内に派出所へ行ってください。',
      },
      {
        q: '旅行途中でホテルから友人宅へ移る場合は？',
        a: '友人宅へ移った時点から24時間以内に新住所での登録が必要です。',
      },
    ],
  },
  ko: {
    seoTitle: '중국 24시간 숙박 등록 확인기 & 공식 온라인 포털 안내 — Go2China',
    seoDesc:
      '중국 출입국관리법 제39·76조 외국인 24시간 숙박 등록 의무를 확인하고, NIA 12367·베이징·상하이 무료 공식 온라인 포털 링크, 24시간 .ics 알림 및 중국어 제시 카드를 받아보세요.',
    eyebrow: '출입국관리법 제39·76조 · 공식 무료 포털',
    heading: '중국 24시간 호텔 · 파출소 숙박 등록 확인기 & 공식 온라인 포털',
    answerFirst:
      '중국 출입국관리법 제39조에 따라 정식 호텔은 체크인 시 자동 신고하지만, 지인 집·민박·개인 임대에 머무는 경우 도착 후 24시간 이내에 본인 또는 집주인이 반드시 신고해야 합니다(제76조 경고 및 최대 2,000위안 벌금). 전국 NIA 12367(s.nia.gov.cn) 및 베이징·상하이 공식 포털에서 무료 온라인 신고가 가능합니다.',
    lastVerifiedLabel: '규정 검증일',
    stepStayType: '1. 중국 본토 숙박 형태',
    stayHotel: '정식 허가 호텔 (프런트 체크인 시 여권 스캔)',
    stayFriends: '친구 · 친지 집 (개인 주거지)',
    stayPrivateRental: '개인 임대 아파트 · 공유숙소 · 민박',
    stepCity: '2. 체류 도시',
    cityNames: {
      beijing: '베이징',
      shanghai: '상하이',
      guangzhou: '광저우',
      shenzhen: '선전',
      hangzhou: '항저우',
      chengdu: '청두',
      other_mainland: '기타 중국 본토 도시',
    },
    stepArrivalDate: '3. 해당 주소 도착일 (선택 · 24시간 마감 .ics 생성용)',
    stepArrivalTime: '도착 시각 (베이징 시간 CST · 선택)',
    stepChangedDoc: '여권/비자 갱신, 주소 변경 또는 숙박등록 확인서가 필요함',
    checkBtn: '24시간 숙박 등록 의무 확인',
    exportIcsBtn: '24시간 마감 알림 저장 (.ics)',
    icsHint: '법정 24시간 마감 6시간 전에 알려주는 브라우저 로컬 .ics를 저장합니다.',
    deadlineLabel: '법정 24시간 등록 마감 (베이징 시간 CST)',
    homestayAskNote:
      '민박/레지던스 팁: 숙소 운영자가 호텔 방식으로 자동 신고하는지 입실 전 확인하세요. 아니라면 24시간 내 직접 신고해야 합니다.',
    reRegisterNote: '재등록 사유: 주소 이전이나 새 여권·비자 발급 시 24시간 내 갱신 등록이 필요합니다.',
    verdicts: {
      hotel_auto_registered: {
        badge: '호텔 자동 신고',
        title: '정식 호텔 체크인 시 프런트에서 자동으로 숙박 등록합니다',
        body: '프런트에 여권 원본을 제시하면 공안 시스템에 자동 등록되므로 별도로 파출소에 갈 필요가 없습니다.',
      },
      hotel_request_receipt: {
        badge: '호텔 자동 신고 · 확인서 요청',
        title: '호텔 자동 등록 — 프런트에 임시숙박등록표 발급을 요청하세요',
        body: '서류 갱신이나 비자 연장·은행 업무용 증빙이 필요하다면 체크인 프런트에 출력본 또는 전자 확인서를 요청하세요.',
      },
      mandatory_24h_register: {
        badge: '24시간 이내 필수 등록',
        title: '도착 후 24시간 이내 반드시 숙박 등록을 완료하세요 (제39·76조)',
        body: '비호텔 숙소는 아래 공식 무료 온라인 포털이나 관할 파출소(派出所)에서 24시간 내 등록해야 합니다(미등록 시 경고 및 최대 2,000위안 벌금). 온라인 실패 시 24시간 내 파출소를 방문하세요.',
      },
    },
    portalsHeading: '선택 도시의 공식 무료 온라인 신고 포털',
    portalLabels: {
      nia_national: 'NIA 전국 통합 온라인 등록 (s.nia.gov.cn / 移民局12367 무료)',
      nia_overview: 'NIA 영문 안내: 외국인 온라인 숙박 등록',
      beijing_psb: '베이징 공안국 온라인 숙박 등록 포털 (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: '베이징시 정부(영문): 24시간 온라인 등록 절차',
      shanghai_suishenban: '상하이시 정부(영문): 수이선반(随申办) 셀프 신고',
      guangzhou_12345: '광저우 12345 공식 숙박 등록 안내',
      shenzhen_psq: '선전시 정부(영문): 온라인 숙박 등록 가이드',
      hangzhou_zheliban: '항저우시 정부: 저리반(浙里办) 숙박 등록 안내',
      chengdu_nia: 'NIA 전국 통합 & 청두 12367 온라인 등록 안내',
    },
    docsHeading: '필수 서류 체크리스트 (온라인 / 파출소 방문)',
    docItems: {
      passport_entry: '본인 여권 원본(신원면 + 유효 비자/입국도장 또는 거류증)',
      host_id: '집주인/호스트 신분증 원본 (타인 주택 최초 신고 시 호스트 협조 필요)',
      property_or_lease: '부동산 소유권증(不动产权证/房产证) 또는 임대차계약서',
      police_fallback: '오프라인 대안: 24시간 임박 시 온라인 실패하면 관할 파출소(派出所) 방문 또는 12367 문의',
    },
    showcardHeading: '파출소 · 호텔 프런트 / 호스트용 중국어 큰글씨 카드',
    showcardDesc: '화면 그대로 보여주어 정확히 의사소통할 수 있는 간체 중국어 카드입니다.',
    showcardPoliceLabel: '관할 파출소 창구(派出所窗口) 제시용',
    showcardHostLabel: '호텔 프런트 또는 호스트 제시용',
    tableHeading: '도시·숙박 형태별 24시간 등록 요약표',
    tableHeaders: ['도시 / 유형', '신고 주체', '무료 공식 온라인 채널', '오프라인 창구'],
    tableRows: [
      ['정식 호텔 (전국)', '호텔 프런트 자동 신고', '호텔 공안 연계망 자동 전송', '필요 시 프런트에 확인서 요청'],
      ['베이징 (비호텔)', '본인 또는 호스트 (24h 내)', '베이징 공안국 포털 / NIA 12367', '관할 파출소 (派出所)'],
      ['상하이 (비호텔)', '본인 또는 호스트 (24h 내)', '수이선반 국제판 / NIA 12367', '관할 파출소 (派出所)'],
      ['광저우·선전·항저우·청두', '본인 또는 호스트 (24h 내)', 's.nia.gov.cn / 12367 + 시 포털', '관할 파출소 (派出所)'],
      ['기타 중국 본토 도시', '본인 또는 호스트 (24h 내)', '전국 NIA s.nia.gov.cn / 12367 (2026-09-21 전국 확대)', '관할 파출소 · 12367'],
    ],
    disclaimerHeading: '참고 정보 안내 (법률 자문 아님)',
    disclaimerBody:
      '중국 출입국관리법 제39·76조 및 공식 공지 요약이며 법률 자문이 아닙니다. 개별 사례는 NIA 12367 또는 관할 파출소에 문의하세요.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA(영문): 출입국관리법 제39조 24시간 숙박 등록',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        '중국 정부망(영문): 외국인 숙박 등록 안내',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA(영문): 전국 온라인 등록 및 12367 서비스',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        '상하이시 정부(영문): 온라인 셀프 숙박 신고',
    },
    relatedHeading: '집주인과의 중국어 소통이나 중국 긴급 연락처가 필요하신가요?',
    relatedDesc: '이중언어 원격 컨시어지나 중국 긴급전화·대사관 가이드를 이용하세요.',
    relatedConciergeBtn: '원격 이중언어 컨시어지 열기',
    relatedEmergencyGuideBtn: '중국 긴급번호·대사관 가이드 읽기',
    faqs: [
      {
        q: '중국 호텔에 묵을 때도 직접 파출소에 가야 하나요?',
        a: '아니요. 정식 호텔은 체크인 시 여권을 스캔해 공안에 자동 등록합니다.',
      },
      {
        q: '친구 집이나 민박에서 24시간 내 신고하지 않으면 어떻게 되나요?',
        a: '출입국관리법 제39·76조에 따라 경고 및 최대 2,000위안의 과태료가 부과될 수 있습니다.',
      },
      {
        q: '파출소에 가지 않고 온라인으로만 등록할 수 있나요?',
        a: '네. 2026년 9월 21일부터 s.nia.gov.cn 및 移民局12367을 통한 전국 온라인 신고가 현장 신고와 동일한 효력을 가집니다. 오류 시 24시간 내 파출소를 방문하세요.',
      },
      {
        q: '여행 중 호텔에서 친구 집으로 옮기면 다시 신고해야 하나요?',
        a: '네. 비호텔 개인 주소로 이동한 시점부터 24시간 이내에 새 주소를 등록해야 합니다.',
      },
    ],
  },
  fr: {
    seoTitle: 'Enregistrement d’hébergement sous 24 h en Chine (Art. 39) — Go2China',
    seoDesc:
      'Vérifiez l’obligation d’enregistrement policier sous 24 h en Chine (Art. 39/76), accédez aux portails officiels gratuits NIA 12367 / Pékin / Shanghai et exportez une alerte .ics.',
    eyebrow: 'Loi d’entrée/sortie Art. 39 & 76 · Portails officiels gratuits',
    heading: 'Vérificateur d’enregistrement d’hébergement sous 24 h en Chine',
    answerFirst:
      'Selon l’article 39 de la loi chinoise d’entrée et de sortie, les hôtels agréés déclarent automatiquement les voyageurs étrangers, mais tout séjour chez des amis/famille ou en location privée doit être enregistré sous 24 heures (art. 76 : avertissement et amende jusqu’à 2 000 RMB). Le dépôt en ligne gratuit national est ouvert sur s.nia.gov.cn / NIA 12367.',
    lastVerifiedLabel: 'Règles vérifiées le',
    stepStayType: '1. Type d’hébergement en Chine continentale',
    stayHotel: 'Hôtel agréé (la réception scanne votre passeport)',
    stayFriends: 'Chez des amis ou de la famille (logement privé)',
    stayPrivateRental: 'Location privée, appartement meublé ou chambre d’hôtes',
    stepCity: '2. Ville du séjour',
    cityNames: {
      beijing: 'Pékin',
      shanghai: 'Shanghai',
      guangzhou: 'Guangzhou',
      shenzhen: 'Shenzhen',
      hangzhou: 'Hangzhou',
      chengdu: 'Chengdu',
      other_mainland: 'Autre ville de Chine continentale',
    },
    stepArrivalDate: '3. Date d’arrivée à cette adresse (facultatif pour alerte .ics 24 h)',
    stepArrivalTime: 'Heure d’arrivée (heure de Pékin CST, facultatif)',
    stepChangedDoc: 'J’ai changé de passeport/visa, d’adresse ou j’ai besoin d’un récépissé',
    checkBtn: 'Vérifier l’obligation 24 h',
    exportIcsBtn: 'Exporter l’alerte d’échéance 24 h (.ics)',
    icsHint: 'Programme localement un rappel 6 heures avant le délai légal de 24 h (heure de Pékin).',
    deadlineLabel: 'Échéance légale des 24 heures (heure de Pékin CST)',
    homestayAskNote:
      'Conseil location/homestay : demandez avant l’arrivée si l’exploitant déclare en régime hôtelier ; sinon déclarez sous 24 h en ligne ou au poste de police.',
    reRegisterNote: 'Déclencheur de réenregistrement : changement d’adresse, nouveau passeport ou nouveau visa exige une mise à jour sous 24 h.',
    verdicts: {
      hotel_auto_registered: {
        badge: 'Déclaration auto par l’hôtel',
        title: 'L’hôtel agréé vous enregistre automatiquement au check-in',
        body: 'Présentez votre passeport original à la réception ; aucune démarche séparée au poste de police n’est requise.',
      },
      hotel_request_receipt: {
        badge: 'Hôtel auto · Demander le récépissé',
        title: 'L’hôtel déclare automatiquement — demandez une attestation imprimée',
        body: 'Pour un renouvellement de visa, un compte bancaire ou un nouveau passeport, demandez à la réception une copie de votre fiche d’enregistrement.',
      },
      mandatory_24h_register: {
        badge: 'Obligatoire sous 24 heures',
        title: 'Vous ou votre hôte DEVEZ vous enregistrer sous 24 h (Art. 39 & 76)',
        body: 'Hors hôtel, déposez votre déclaration gratuite sur le portail officiel ci-dessous ou au poste de police local (派出所) sous 24 h (amende jusqu’à 2 000 RMB en cas de défaut).',
      },
    },
    portalsHeading: 'Portails officiels GRATUITS vérifiés pour votre ville',
    portalLabels: {
      nia_national: 'Portail national NIA (s.nia.gov.cn / NIA 12367 gratuit)',
      nia_overview: 'Guide anglais NIA : enregistrement en ligne',
      beijing_psb: 'Portail police de Pékin (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: 'Beijing Gov (EN) : guide pas-à-pas 24 h',
      shanghai_suishenban: 'Shanghai Gov (EN) : Suishenban (随申办) en ligne',
      guangzhou_12345: 'Guangzhou 12345 : guide d’enregistrement',
      shenzhen_psq: 'Shenzhen Gov (EN) : guide d’enregistrement en ligne',
      hangzhou_zheliban: 'Hangzhou Gov : guide Zheliban (浙里办)',
      chengdu_nia: 'NIA national & Chengdu 12367 en ligne',
    },
    docsHeading: 'Pièces requises (en ligne ou commissariat local)',
    docItems: {
      passport_entry: 'Passeport original (page identité + visa/tampon d’entrée)',
      host_id: 'Pièce d’identité originale de l’hôte (assistance requise pour une 1re déclaration)',
      property_or_lease: 'Titre de propriété (不动产权证 / 房产证) ou bail signé indiquant l’adresse exacte',
      police_fallback: 'En cas d’échec en ligne, présentez-vous au poste de police local (派出所) dans les 24 h ou appelez le 12367',
    },
    showcardHeading: 'Cartes plein écran en chinois (commissariat & hôtel / hôte)',
    showcardDesc: 'Montrez directement ces cartes en chinois simplifié sur votre écran.',
    showcardPoliceLabel: 'Au guichet du poste de police (派出所窗口)',
    showcardHostLabel: 'À la réception de l’hôtel ou à votre hôte',
    tableHeading: 'Synthèse par ville et type d’hébergement',
    tableHeaders: ['Ville / Cas', 'Qui déclare', 'Portail en ligne officiel gratuit', 'Recours sur place'],
    tableRows: [
      ['Hôtel agréé (national)', 'Réception de l’hôtel automatiquement', 'Réseau hôtelier connecté à la police', 'Demander le récépissé à l’accueil'],
      ['Pékin (hors hôtel)', 'Voyageur ou hôte sous 24 h', 'Portail PSB Pékin / NIA 12367', 'Poste de police local (派出所)'],
      ['Shanghai (hors hôtel)', 'Voyageur ou hôte sous 24 h', 'Suishenban International / NIA 12367', 'Poste de police local (派出所)'],
      ['Guangzhou / Shenzhen / Hangzhou / Chengdu', 'Voyageur ou hôte sous 24 h', 's.nia.gov.cn / 12367 + portails locaux', 'Poste de police local (派出所)'],
      ['Autres villes continentales', 'Voyageur ou hôte sous 24 h', 'NIA s.nia.gov.cn / 12367 (national depuis 21/09/2026)', 'Poste de police · Ligne 12367'],
    ],
    disclaimerHeading: 'Information de référence — pas un avis juridique',
    disclaimerBody:
      'Basé sur les articles 39 et 76 de la loi chinoise d’entrée/sortie. Ne constitue pas un conseil juridique ; appelez la ligne officielle NIA 12367 pour tout cas particulier.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA (EN) : Article 39 — Enregistrement sous 24 heures',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        'gov.cn (EN) : Guide d’enregistrement d’hébergement',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA (EN) : Services en ligne 12367',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        'Shanghai Gov (EN) : Déclaration en ligne',
    },
    relatedHeading: 'Besoin d’aide bilingue avec un propriétaire ou des numéros d’urgence ?',
    relatedDesc: 'Utilisez notre Conciergerie bilingue à distance ou consultez les numéros d’urgence en Chine.',
    relatedConciergeBtn: 'Ouvrir la Conciergerie bilingue',
    relatedEmergencyGuideBtn: 'Numéros d’urgence et ambassades',
    faqs: [
      {
        q: 'Dois-je aller au commissariat si je loge dans un hôtel en Chine ?',
        a: 'Non, les hôtels agréés transmettent automatiquement les données de votre passeport à la police lors du check-in.',
      },
      {
        q: 'Quelle sanction en cas d’oubli d’enregistrement sous 24 h chez un proche ?',
        a: 'Les articles 39 et 76 prévoient un avertissement et une amende pouvant atteindre 2 000 RMB.',
      },
      {
        q: 'L’enregistrement en ligne a-t-il la même valeur légale qu’au commissariat ?',
        a: 'Oui, depuis le 21 septembre 2026 la plateforme nationale NIA (s.nia.gov.cn / 12367) a la même validité juridique partout en Chine continentale.',
      },
      {
        q: 'Et si je quitte un hôtel pour loger chez un ami ?',
        a: 'Vous disposez de 24 heures à compter de l’arrivée chez votre ami pour enregistrer cette nouvelle adresse.',
      },
    ],
  },
  es: {
    seoTitle: 'Registro policial de alojamiento 24 h en China (Art. 39) — Go2China',
    seoDesc:
      'Verifica la norma china de registro de alojamiento en 24 horas (Art. 39/76), accede a portales oficiales gratuitos NIA 12367 / Pekín / Shanghái y exporta alerta .ics.',
    eyebrow: 'Ley de Entrada y Salida Art. 39 y 76 · Portales gratuitos',
    heading: 'Verificador de registro de alojamiento en 24 horas en China',
    answerFirst:
      'Según el artículo 39 de la Ley de Entrada y Salida de China, los hoteles con licencia registran automáticamente a los huéspedes extranjeros, pero quienes se alojen con amigos/familia o en alquileres privados DEBEN registrarse en 24 horas (art. 76: multa de hasta 2.000 RMB). El registro online gratuito nacional funciona en s.nia.gov.cn y NIA 12367.',
    lastVerifiedLabel: 'Reglas verificadas',
    stepStayType: '1. ¿Dónde te alojas en China continental?',
    stayHotel: 'Hotel con licencia (recepción escanea tu pasaporte)',
    stayFriends: 'Casa de amigos o familiares (vivienda privada)',
    stayPrivateRental: 'Apartamento de alquiler, piso turístico o casa particular',
    stepCity: '2. Ciudad de la estancia',
    cityNames: {
      beijing: 'Pekín',
      shanghai: 'Shanghái',
      guangzhou: 'Guangzhou',
      shenzhen: 'Shenzhen',
      hangzhou: 'Hangzhou',
      chengdu: 'Chengdu',
      other_mainland: 'Otra ciudad de China continental',
    },
    stepArrivalDate: '3. Fecha de llegada a esta dirección (opcional para alerta .ics 24 h)',
    stepArrivalTime: 'Hora de llegada (hora de Pekín CST, opcional)',
    stepChangedDoc: 'Renové pasaporte/visa, cambié de dirección o necesito justificante',
    checkBtn: 'Comprobar obligación de 24 h',
    exportIcsBtn: 'Exportar alerta de plazo 24 h (.ics)',
    icsHint: 'Crea un recordatorio local 6 horas antes del límite legal de 24 h (hora de Pekín).',
    deadlineLabel: 'Fecha límite legal de 24 horas (hora de Pekín CST)',
    homestayAskNote:
      'Consejo alquiler/homestay: pregunta antes si registran como hotel; si no, tú o el anfitrión debéis declarar en 24 horas.',
    reRegisterNote: 'Nuevo registro obligatorio: cambiar de dirección o renovar pasaporte/visa exige actualizar en 24 horas.',
    verdicts: {
      hotel_auto_registered: {
        badge: 'Registro automático del hotel',
        title: 'El hotel con licencia te registra automáticamente al hacer check-in',
        body: 'Muestra tu pasaporte original en recepción; el hotel lo transmite a la policía y no necesitas ir a comisaría.',
      },
      hotel_request_receipt: {
        badge: 'Hotel automático · Pide justificante',
        title: 'El hotel te registra — pide una copia del comprobante en recepción',
        body: 'Si necesitas constancia para banco, renovación o cambio de documento, solicita en recepción el comprobante impreso o digital.',
      },
      mandatory_24h_register: {
        badge: 'Obligatorio en 24 horas',
        title: 'Tú o tu anfitrión DEBÉIS registraros en 24 horas (Art. 39 y 76)',
        body: 'Para estancias fuera de hotel, usa el portal oficial gratuito de abajo o acude a la comisaría local (派出所) en 24 h (multa de hasta 2.000 RMB). Si falla online, acude a comisaría antes de las 24 h.',
      },
    },
    portalsHeading: 'Portales oficiales GRATUITOS verificados para tu ciudad',
    portalLabels: {
      nia_national: 'Portal nacional NIA (s.nia.gov.cn / NIA 12367 gratuito)',
      nia_overview: 'Guía NIA (EN): registro online de alojamiento',
      beijing_psb: 'Portal PSB Pekín (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: 'Beijing Gov (EN): guía paso a paso 24 h',
      shanghai_suishenban: 'Shanghai Gov (EN): Suishenban (随申办) online',
      guangzhou_12345: 'Guangzhou 12345: guía de registro',
      shenzhen_psq: 'Shenzhen Gov (EN): registro online',
      hangzhou_zheliban: 'Hangzhou Gov: guía Zheliban (浙里办)',
      chengdu_nia: 'NIA nacional y Chengdu 12367 online',
    },
    docsHeading: 'Lista de documentos requeridos (online o comisaría)',
    docItems: {
      passport_entry: 'Pasaporte original (página de datos + visa/sello de entrada)',
      host_id: 'Documento de identidad original del anfitrión (para primer registro en su vivienda)',
      property_or_lease: 'Título de propiedad (不动产权证 / 房产证) o contrato de alquiler firmado',
      police_fallback: 'Si el trámite online falla, acude a la comisaría local (派出所) dentro de las 24 h o llama al 12367',
    },
    showcardHeading: 'Tarjetas en chino (comisaría y hotel / anfitrión)',
    showcardDesc: 'Muestra estas tarjetas en chino simplificado directamente en tu pantalla.',
    showcardPoliceLabel: 'En comisaría local (派出所窗口)',
    showcardHostLabel: 'En recepción del hotel o al anfitrión',
    tableHeading: 'Resumen por ciudad y tipo de alojamiento',
    tableHeaders: ['Ciudad / Caso', 'Quién registra', 'Portal online oficial gratuito', 'Alternativa presencial'],
    tableRows: [
      ['Hotel con licencia (nacional)', 'Recepción del hotel automáticamente', 'Sistema policial hotelero automático', 'Pedir justificante en recepción'],
      ['Pekín (no hotel)', 'Huésped o anfitrión en 24 h', 'Portal PSB Pekín / NIA 12367', 'Comisaría local (派出所)'],
      ['Shanghái (no hotel)', 'Huésped o anfitrión en 24 h', 'Suishenban Internacional / NIA 12367', 'Comisaría local (派出所)'],
      ['Guangzhou / Shenzhen / Hangzhou / Chengdu', 'Huésped o anfitrión en 24 h', 's.nia.gov.cn / 12367 + portales locales', 'Comisaría local (派出所)'],
      ['Resto de China continental', 'Huésped o anfitrión en 24 h', 'NIA s.nia.gov.cn / 12367 (nacional desde 21/09/2026)', 'Comisaría · Línea 12367'],
    ],
    disclaimerHeading: 'Referencia informativa — no es asesoría legal',
    disclaimerBody:
      'Basado en los artículos 39 y 76 de la Ley de Entrada y Salida de China. Para casos concretos llama al 12367 o consulta a la comisaría local.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA (EN): Artículo 39 — Registro en 24 horas',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        'gov.cn (EN): Guía de registro de alojamiento',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA (EN): Registro online y 12367',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        'Shanghai Gov (EN): Declaración online',
    },
    relatedHeading: '¿Necesitas ayuda bilingüe con tu anfitrión o teléfonos de emergencia?',
    relatedDesc: 'Solicita apoyo en Go2China Concierge o guarda nuestra guía de emergencias en China.',
    relatedConciergeBtn: 'Abrir Concierge bilingüe',
    relatedEmergencyGuideBtn: 'Ver teléfonos de emergencia y embajadas',
    faqs: [
      {
        q: '¿Debo ir a la policía si me alojo en un hotel en China?',
        a: 'No. Los hoteles autorizados envían tus datos de pasaporte automáticamente a la policía en el check-in.',
      },
      {
        q: '¿Cuál es la sanción por no registrarse en 24 h en casa de amigos?',
        a: 'Los artículos 39 y 76 contemplan advertencia y multa de hasta 2.000 RMB.',
      },
      {
        q: '¿El registro online tiene la misma validez legal que ir a comisaría?',
        a: 'Sí. Desde el 21 de septiembre de 2026 el portal nacional NIA (s.nia.gov.cn / 12367) tiene plena validez legal en todo el país.',
      },
      {
        q: '¿Qué pasa si paso de un hotel a casa de un amigo?',
        a: 'Debes registrar la nueva dirección privada dentro de las 24 horas posteriores a tu llegada allí.',
      },
    ],
  },
  ru: {
    seoTitle: 'Регистрация проживания иностранцев в Китае за 24 часа (Ст. 39) — Go2China',
    seoDesc:
      'Проверьте обязанность регистрации за 24 часа в Китае (ст. 39/76), перейдите на официальные бесплатные порталы NIA 12367 / Пекин / Шанхай и скачайте напоминание .ics.',
    eyebrow: 'Закон о въезде/выезде ст. 39 и 76 · Бесплатные порталы',
    heading: 'Проверка регистрации проживания в Китае за 24 часа',
    answerFirst:
      'По статье 39 Закона КНР о въезде и выезде лицензированные отели регистрируют иностранцев автоматически, а проживающие у друзей/родных или в частной аренде ОБЯЗАНЫ зарегистрироваться за 24 часа (ст. 76: предупреждение и штраф до 2 000 юаней). Бесплатная онлайн-регистрация работает по всей стране через s.nia.gov.cn и NIA 12367.',
    lastVerifiedLabel: 'Правила проверены',
    stepStayType: '1. Где вы останавливаетесь в материковом Китае?',
    stayHotel: 'Лицензированный отель (ресепшен сканирует паспорт)',
    stayFriends: 'У друзей или родственников (частное жильё)',
    stayPrivateRental: 'Частная аренда квартиры / апартаменты / хоумстей',
    stepCity: '2. Город пребывания',
    cityNames: {
      beijing: 'Пекин',
      shanghai: 'Шанхай',
      guangzhou: 'Гуанчжоу',
      shenzhen: 'Шэньчжэнь',
      hangzhou: 'Ханчжоу',
      chengdu: 'Чэнду',
      other_mainland: 'Другой город материкового Китая',
    },
    stepArrivalDate: '3. Дата прибытия по адресу (для напоминания .ics за 24 ч)',
    stepArrivalTime: 'Время прибытия (время Пекина CST, опц.)',
    stepChangedDoc: 'Сменил паспорт/визу, адрес или нужна справка о регистрации',
    checkBtn: 'Проверить требование 24 ч',
    exportIcsBtn: 'Скачать напоминание о сроке 24 ч (.ics)',
    icsHint: 'Локальное напоминание за 6 часов до истечения 24-часового срока (по Пекину).',
    deadlineLabel: 'Законный срок 24 часа (время Пекина CST)',
    homestayAskNote:
      'Совет по апартаментам: заранее уточните, подаёт ли хозяин данные как отель; если нет — регистрация обязательна в течение 24 часов.',
    reRegisterNote: 'Повторная регистрация: при смене адреса, паспорта или визы нужно обновиться за 24 часа.',
    verdicts: {
      hotel_auto_registered: {
        badge: 'Отель регистрирует сам',
        title: 'Лицензированный отель регистрирует вас автоматически при заселении',
        body: 'Предъявите оригинал паспорта на ресепшене — отель передаст данные в полицию, отдельный визит в участок не нужен.',
      },
      hotel_request_receipt: {
        badge: 'Отель сам · Попросите справку',
        title: 'Отель регистрирует автоматически — попросите распечатку справки',
        body: 'Если нужна справка для банка, продления визы или нового паспорта, запросите бланк временной регистрации на ресепшене.',
      },
      mandatory_24h_register: {
        badge: 'Обязательно за 24 часа',
        title: 'Вы или хозяин ОБЯЗАНЫ зарегистрироваться за 24 часа (ст. 39 и 76)',
        body: 'Вне отеля подайте бесплатную заявку на официальном портале ниже или в местном участке полиции (派出所) в течение 24 ч (штраф до 2 000 юаней). При ошибке онлайн обратитесь в участок до истечения 24 ч.',
      },
    },
    portalsHeading: 'Официальные БЕСПЛАТНЫЕ онлайн-порталы для вашего города',
    portalLabels: {
      nia_national: 'Общенациональный портал NIA (s.nia.gov.cn / NIA 12367 бесплатно)',
      nia_overview: 'Гид NIA (EN): онлайн-регистрация иностранцев',
      beijing_psb: 'Портал полиции Пекина (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: 'Beijing Gov (EN): пошаговая инструкция 24 ч',
      shanghai_suishenban: 'Shanghai Gov (EN): Suishenban (随申办) онлайн',
      guangzhou_12345: 'Гуанчжоу 12345: инструкция по регистрации',
      shenzhen_psq: 'Shenzhen Gov (EN): онлайн-регистрация',
      hangzhou_zheliban: 'Ханчжоу Gov: инструкция Zheliban (浙里办)',
      chengdu_nia: 'NIA общенациональный и Чэнду 12367',
    },
    docsHeading: 'Список документов (онлайн или участок полиции)',
    docItems: {
      passport_entry: 'Оригинал паспорта (страница с фото + виза/штамп въезда)',
      host_id: 'Оригинал ID хозяина жилья (при первой подаче в чужом жилье нужна помощь хозяина)',
      property_or_lease: 'Свидетельство о собственности (不动产权证 / 房产证) или подписанный договор аренды',
      police_fallback: 'Офлайн-запас: при сбое онлайн обратитесь в участок полиции (派出所) в пределах 24 ч или звоните 12367',
    },
    showcardHeading: 'Карточки на китайском (участок полиции и отель / хозяин)',
    showcardDesc: 'Покажите этот крупный текст на упрощённом китайском напрямую с экрана.',
    showcardPoliceLabel: 'В окне участка полиции (派出所窗口)',
    showcardHostLabel: 'На ресепшене отеля или хозяину квартиры',
    tableHeading: 'Сводка по городам и типам проживания',
    tableHeaders: ['Город / сценарий', 'Кто подаёт', 'Официальный онлайн-портал', 'Офлайн-вариант'],
    tableRows: [
      ['Лицензированный отель (весь Китай)', 'Ресепшен отеля автоматически', 'Автоматическая связь отеля с полицией', 'Запросить справку на ресепшене'],
      ['Пекин (не отель)', 'Гость или хозяин за 24 ч', 'Портал PSB Пекина / NIA 12367', 'Местный участок (派出所)'],
      ['Шанхай (не отель)', 'Гость или хозяин за 24 ч', 'Suishenban International / NIA 12367', 'Местный участок (派出所)'],
      ['Гуанчжоу / Шэньчжэнь / Ханчжоу / Чэнду', 'Гость или хозяин за 24 ч', 's.nia.gov.cn / 12367 + городские порталы', 'Местный участок (派出所)'],
      ['Остальные города материка', 'Гость или хозяин за 24 ч', 'NIA s.nia.gov.cn / 12367 (по всей стране с 21.09.2026)', 'Участок полиции · Линия 12367'],
    ],
    disclaimerHeading: 'Справочная информация — не юридическая консультация',
    disclaimerBody:
      'Составлено по статьям 39 и 76 Закона КНР о въезде и выезде. Не является юридической консультацией; для конкретных случаев звоните 12367.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA (EN): Статья 39 — регистрация за 24 часа',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        'gov.cn (EN): гид по регистрации проживания',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA (EN): онлайн-сервис 12367',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        'Shanghai Gov (EN): онлайн-декларация проживания',
    },
    relatedHeading: 'Нужна двуязычная помощь с хозяином или номера экстренных служб?',
    relatedDesc: 'Обратитесь в удалённый консьерж Go2China или откройте справочник экстренных телефонов.',
    relatedConciergeBtn: 'Открыть двуязычный консьерж',
    relatedEmergencyGuideBtn: 'Экстренные номера и посольства',
    faqs: [
      {
        q: 'Нужно ли идти в полицию, если я живу в отеле в Китае?',
        a: 'Нет. Лицензированные отели автоматически отправляют данные вашего паспорта в полицию при заселении.',
      },
      {
        q: 'Какой штраф за отсутствие регистрации за 24 часа у друзей?',
        a: 'По статьям 39 и 76 возможны предупреждение и штраф до 2 000 юаней.',
      },
      {
        q: 'Имеет ли онлайн-регистрация ту же силу, что визит в участок?',
        a: 'Да. С 21 сентября 2026 года общенациональная онлайн-регистрация NIA (s.nia.gov.cn / 12367) имеет равную юридическую силу.',
      },
      {
        q: 'Нужно ли регистрироваться при переезде из отеля к другу?',
        a: 'Да, переезд на частный адрес запускает 24-часовой срок регистрации по новому адресу.',
      },
    ],
  },
  de: {
    seoTitle: 'China 24-Stunden-Meldepflicht & offizielle Online-Portale — Go2China',
    seoDesc:
      'Prüfen Sie Chinas 24-Stunden-Meldepflicht für Ausländer (Art. 39/76), finden Sie kostenlose offizielle Portale (NIA 12367, Peking, Shanghai) und exportieren Sie eine .ics-Erinnerung.',
    eyebrow: 'Ein-/Ausreisegesetz Art. 39 & 76 · Kostenlose Portale',
    heading: 'China 24-Stunden-Hotel- & Polizeimeldepflicht-Prüfer',
    answerFirst:
      'Nach Art. 39 des chinesischen Ein- und Ausreisegesetzes melden lizenzierte Hotels ausländische Gäste automatisch an, während Übernachtungen bei Freunden, Familie oder in Privatunterkünften innerhalb von 24 Stunden gemeldet werden MÜSSEN (Art. 76: Verwarnung & Bußgeld bis 2.000 RMB). Landesweit kostenlos online über s.nia.gov.cn & NIA 12367.',
    lastVerifiedLabel: 'Regeln geprüft am',
    stepStayType: '1. Wo übernachten Sie in Festlandchina?',
    stayHotel: 'Lizenziertes Hotel (Rezeption scannt Reisepass)',
    stayFriends: 'Bei Freunden oder Familie (Privatwohnung)',
    stayPrivateRental: 'Privat gemietete Wohnung, Apartment oder Homestay',
    stepCity: '2. Stadt des Aufenthalts',
    cityNames: {
      beijing: 'Peking',
      shanghai: 'Shanghai',
      guangzhou: 'Guangzhou',
      shenzhen: 'Shenzhen',
      hangzhou: 'Hangzhou',
      chengdu: 'Chengdu',
      other_mainland: 'Andere Stadt in Festlandchina',
    },
    stepArrivalDate: '3. Ankunftsdatum an dieser Adresse (optional für 24h-.ics)',
    stepArrivalTime: 'Ankunftszeit (Pekinger Zeit CST, optional)',
    stepChangedDoc: 'Neuer Pass/Visum, Adresswechsel oder Meldebestätigung benötigt',
    checkBtn: '24-Stunden-Meldepflicht prüfen',
    exportIcsBtn: '24h-Frist-Erinnerung exportieren (.ics)',
    icsHint: 'Erzeugt lokal eine Erinnerung 6 Stunden vor Ablauf der 24-Stunden-Frist (CST).',
    deadlineLabel: 'Gesetzliche 24-Stunden-Frist (Pekinger Zeit CST)',
    homestayAskNote:
      'Homestay-Tipp: Fragen Sie vor Anreise, ob der Anbieter als Hotel meldet; falls nicht, müssen Sie oder der Gastgeber binnen 24 h melden.',
    reRegisterNote: 'Neumeldung nötig bei Adresswechsel, neuem Reisepass oder neuem Visum binnen 24 h.',
    verdicts: {
      hotel_auto_registered: {
        badge: 'Hotel meldet automatisch',
        title: 'Lizenziertes Hotel meldet Sie beim Check-in automatisch an',
        body: 'Zeigen Sie Ihren Originalpass an der Rezeption vor — ein separater Besuch bei der Polizeistation ist nicht nötig.',
      },
      hotel_request_receipt: {
        badge: 'Hotel automatisch · Beleg anfordern',
        title: 'Hotel meldet automatisch — Meldebeleg an der Rezeption erbitten',
        body: 'Wenn Sie einen Nachweis (z. B. für Bank, Visumsverlängerung oder neuen Pass) brauchen, bitten Sie um Ausdruck des Meldeformulars.',
      },
      mandatory_24h_register: {
        badge: 'Pflicht innerhalb von 24 Stunden',
        title: 'Sie oder Ihr Gastgeber MÜSSEN sich binnen 24 h melden (Art. 39 & 76)',
        body: 'Nutzen Sie das kostenlose offizielle Online-Portal unten oder gehen Sie zur zuständigen Polizeiwache (派出所) binnen 24 h (Bußgeld bis 2.000 RMB). Bei Online-Fehler rechtzeitig zur Wache gehen.',
      },
    },
    portalsHeading: 'Geprüfte KOSTENLOSE offizielle Online-Portale für Ihre Stadt',
    portalLabels: {
      nia_national: 'Landesweites NIA-Portal (s.nia.gov.cn / NIA 12367 kostenlos)',
      nia_overview: 'NIA-Guide (EN): Online-Unterkunftsregistrierung',
      beijing_psb: 'Polizei-Portal Peking (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: 'Beijing Gov (EN): Schritt-für-Schritt-Anleitung 24 h',
      shanghai_suishenban: 'Shanghai Gov (EN): Suishenban (随申办) Online-Portal',
      guangzhou_12345: 'Guangzhou 12345: Registrierungsleitfaden',
      shenzhen_psq: 'Shenzhen Gov (EN): Online-Registrierung',
      hangzhou_zheliban: 'Hangzhou Gov: Zheliban-Leitfaden (浙里办)',
      chengdu_nia: 'NIA landesweit & Chengdu 12367 Online-Meldung',
    },
    docsHeading: 'Erforderliche Unterlagen (Online oder Polizeiwache)',
    docItems: {
      passport_entry: 'Original-Reisepass (Datenseite + gültiges Visum/Einreisestempel)',
      host_id: 'Original-Ausweis des Gastgebers (bei Erstmeldung in fremder Wohnung hilft der Gastgeber)',
      property_or_lease: 'Eigentumsurkunde (不动产权证 / 房产证) oder unterschriebener Mietvertrag',
      police_fallback: 'Offline-Fallback: Bei Online-Problemen binnen 24 h zur Polizeiwache (派出所) oder NIA 12367 anrufen',
    },
    showcardHeading: 'Chinesische Zeigekarten (Polizeiwache & Hotel / Gastgeber)',
    showcardDesc: 'Zeigen Sie diese Karten in vereinfachtem Chinesisch direkt auf Ihrem Display.',
    showcardPoliceLabel: 'Am Schalter der Polizeiwache (派出所窗口)',
    showcardHostLabel: 'An der Hotelrezeption oder beim Gastgeber',
    tableHeading: '24-Stunden-Meldepflicht nach Stadt & Unterkunft',
    tableHeaders: ['Stadt / Szenario', 'Wer meldet', 'Kostenloses Online-Portal', 'Offline-Alternative'],
    tableRows: [
      ['Lizenziertes Hotel (landesweit)', 'Hotelrezeption automatisch', 'Automatisches Hotel-Polizeisystem', 'Meldebeleg an der Rezeption erbitten'],
      ['Peking (Privat)', 'Gast oder Gastgeber binnen 24 h', 'PSB-Portal Peking / NIA 12367', 'Lokale Polizeiwache (派出所)'],
      ['Shanghai (Privat)', 'Gast oder Gastgeber binnen 24 h', 'Suishenban International / NIA 12367', 'Lokale Polizeiwache (派出所)'],
      ['Guangzhou / Shenzhen / Hangzhou / Chengdu', 'Gast oder Gastgeber binnen 24 h', 's.nia.gov.cn / 12367 + Stadtportale', 'Lokale Polizeiwache (派出所)'],
      ['Übriges Festlandchina', 'Gast oder Gastgeber binnen 24 h', 'NIA s.nia.gov.cn / 12367 (landesweit seit 21.09.2026)', 'Polizeiwache · Hotline 12367'],
    ],
    disclaimerHeading: 'Informationshinweis — keine Rechtsberatung',
    disclaimerBody:
      'Zusammengefasst aus Art. 39 & 76 des Ein- und Ausreisegesetzes der VR China. Keine formelle Rechtsberatung; für Einzelfälle NIA-Hotline 12367 anrufen.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA (EN): Artikel 39 — 24-Stunden-Meldepflicht',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        'gov.cn (EN): Leitfaden zur Unterkunftsregistrierung',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA (EN): Online-Meldung & 12367',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        'Shanghai Gov (EN): Online-Selbstanmeldung',
    },
    relatedHeading: 'Zweisprachige Hilfe mit Vermietern oder Notrufnummern benötigt?',
    relatedDesc: 'Nutzen Sie den zweisprachigen Go2China Concierge oder unseren Notruf-Guide.',
    relatedConciergeBtn: 'Zweisprachigen Concierge öffnen',
    relatedEmergencyGuideBtn: 'Notrufnummern & Botschaften ansehen',
    faqs: [
      {
        q: 'Müssen Hotelgäste in China selbst zur Polizeiwache gehen?',
        a: 'Nein. Lizenzierte Hotels übermitteln Ihre Passdaten beim Check-in automatisch an die Polizei.',
      },
      {
        q: 'Welche Strafe droht bei versäumter 24h-Meldung bei Freunden?',
        a: 'Nach Art. 39 und 76 drohen eine Verwarnung sowie ein Bußgeld bis 2.000 RMB.',
      },
      {
        q: 'Ist die Online-Meldung rechtlich gleichwertig mit dem Besuch auf der Wache?',
        a: 'Ja. Seit dem 21. September 2026 ist das landesweite NIA-Onlineverfahren (s.nia.gov.cn / 12367) rechtlich gleichgestellt.',
      },
      {
        q: 'Was gilt beim Wechsel vom Hotel zu Freunden?',
        a: 'Ab Einzug in die Privatwohnung beginnt die 24-Stunden-Frist für die neue Adresse.',
      },
    ],
  },
  ar: {
    seoTitle: 'فحص تسجيل السكن خلال 24 ساعة في الصين وبوابات التسجيل الرسمية — Go2China',
    seoDesc:
      'تحقق من قانون تسجيل إقامة الأجانب خلال 24 ساعة في الصين (المادتان 39 و76)، وتوجّه إلى بوابات NIA 12367 وبكين وشنغهاي المجانية مع تنبيه .ics وبطاقات عرض صينية.',
    eyebrow: 'المادتان 39 و76 من قانون الدخول والخروج · بوابات مجانية',
    heading: 'فحص تسجيل السكن في الفنادق والشرطة خلال 24 ساعة في الصين',
    answerFirst:
      'بموجب المادة 39 من قانون الدخول والخروج الصيني، تسجّل الفنادق المرخصة النزلاء الأجانب تلقائياً عند تسجيل الدخول، بينما يجب على المقيمين لدى الأصدقاء أو العائلة أو في الشقق الخاصة التسجيل خلال 24 ساعة من الوصول (المادة 76: إنذار وغرامة حتى 2,000 يوان). يتوفر التسجيل الإلكتروني المجاني وطنياً عبر s.nia.gov.cn وNIA 12367.',
    lastVerifiedLabel: 'تاريخ التحقق من القواعد',
    stepStayType: '1. أين تقيم في البر الصيني؟',
    stayHotel: 'فندق مرخّص (يمسح الاستقبال جواز السفر عند الدخول)',
    stayFriends: 'لدى أصدقاء أو أقارب (سكن خاص)',
    stayPrivateRental: 'شقة مؤجرة خاصة أو مسكن قصير الأمد',
    stepCity: '2. مدينة الإقامة',
    cityNames: {
      beijing: 'بكين',
      shanghai: 'شنغهاي',
      guangzhou: 'قوانغتشو',
      shenzhen: 'شنتشن',
      hangzhou: 'هانغتشو',
      chengdu: 'تشنغدو',
      other_mainland: 'مدينة أخرى في البر الصيني',
    },
    stepArrivalDate: '3. تاريخ الوصول إلى هذا العنوان (اختياري لتنبيه .ics لـ 24 ساعة)',
    stepArrivalTime: 'وقت الوصول (توقيت بكين CST، اختياري)',
    stepChangedDoc: 'جددت جوازي/تأشيرتي أو غيّرت العنوان أو أحتاج إيصال تسجيل',
    checkBtn: 'فحص التزام التسجيل خلال 24 ساعة',
    exportIcsBtn: 'تصدير تنبيه مهلة 24 ساعة (.ics)',
    icsHint: 'يضبط تذكيراً محلياً قبل انتهاء مهلة 24 ساعة بـ 6 ساعات بتوقيت بكين.',
    deadlineLabel: 'الموعد القانوني النهائي خلال 24 ساعة (توقيت بكين CST)',
    homestayAskNote:
      'نصيحة الشقق الخاصة: اسأل المضيف قبل الوصول هل يسجل بنظام الفنادق؛ وإن لم يفعل، يلزم التسجيل خلال 24 ساعة.',
    reRegisterNote: 'موجب إعادة التسجيل: تغيير العنوان أو تجديد الجواز/التأشيرة يتطلب التحديث خلال 24 ساعة.',
    verdicts: {
      hotel_auto_registered: {
        badge: 'تسجيل تلقائي عبر الفندق',
        title: 'يسجّلك الفندق المرخّص تلقائياً عند تسجيل الدخول',
        body: 'قدّم جواز سفرك الأصلي في مكتب الاستقبال؛ يُرسل الفندق البيانات للشرطة ولا داعي لزيارة مركز الشرطة.',
      },
      hotel_request_receipt: {
        badge: 'تسجيل فندقي · اطلب الإيصال',
        title: 'يسجّلك الفندق تلقائياً — اطلب نسخة من إيصال التسجيل من الاستقبال',
        body: 'إذا كنت تحتاج إثبات سكن للبنك أو تمديد التأشيرة أو بعد تجديد الجواز، اطلب نسخة ورقية أو إلكترونية من الاستقبال.',
      },
      mandatory_24h_register: {
        badge: 'إلزامي خلال 24 ساعة',
        title: 'يجب عليك أو على مضيفك التسجيل خلال 24 ساعة من الوصول (المادتان 39 و76)',
        body: 'للإقامة خارج الفنادق، قدّم التسجيل المجاني عبر البوابة الرسمية أدناه أو في مركز الشرطة المحلي (派出所) خلال 24 ساعة (غرامة تصل إلى 2,000 يوان). إن تعذر الإرسال الإلكتروني توجه للمركز قبل انتهاء المهلة.',
      },
    },
    portalsHeading: 'البوابات الرسمية المجانية الموثّقة لمدينتك',
    portalLabels: {
      nia_national: 'البوابة الوطنية الموحدة NIA (s.nia.gov.cn / 12367 مجاناً)',
      nia_overview: 'دليل NIA الإنجليزي: التسجيل الإلكتروني للأجانب',
      beijing_psb: 'بوابة شرطة بكين للتسجيل الإلكتروني (zwfw.gaj.beijing.gov.cn)',
      beijing_guide: 'حكومة بكين (EN): خطوات التسجيل خلال 24 ساعة',
      shanghai_suishenban: 'حكومة شنغهاي (EN): بوابة Suishenban (随申办)',
      guangzhou_12345: 'بوابة قوانغتشو 12345: دليل تسجيل السكن',
      shenzhen_psq: 'حكومة شنتشن (EN): التسجيل الإلكتروني للسكن',
      hangzhou_zheliban: 'حكومة هانغتشو: دليل Zheliban (浙里办)',
      chengdu_nia: 'إشعار NIA الوطني وتشنغدو 12367 الإلكتروني',
    },
    docsHeading: 'قائمة المستندات المطلوبة (إلكترونياً أو بمركز الشرطة)',
    docItems: {
      passport_entry: 'جواز السفر الأصلي (صفحة البيانات + التأشيرة/ختم الدخول)',
      host_id: 'هوية المضيف الأصلية (لأول تسجيل بمنزل شخص آخر يُستحسن تعاون المضيف)',
      property_or_lease: 'صك ملكية العقار (不动产权证 / 房产证) أو عقد إيجار موقّع بالعنوان الكامل',
      police_fallback: 'البديل الحضوري: عند فشل التسجيل الإلكتروني توجه لمركز الشرطة المحلي (派出所) ضمن 24 ساعة أو اتصل بـ 12367',
    },
    showcardHeading: 'بطاقات عرض صينية واضحة (مركز الشرطة والفندق / المضيف)',
    showcardDesc: 'أظهر هذه البطاقات بالصينية المبسطة مباشرة على شاشتك — مقفلة من اليسار لليمين لوضوح القراءة.',
    showcardPoliceLabel: 'عند شباك مركز الشرطة المحلي (派出所窗口)',
    showcardHostLabel: 'لمكتب استقبال الفندق أو المضيف الخاص',
    tableHeading: 'ملخص قواعد التسجيل خلال 24 ساعة حسب المدينة ونوع الإقامة',
    tableHeaders: ['المدينة / الحالة', 'جهة التسجيل', 'البوابة الرسمية المجانية', 'البديل الحضوري'],
    tableRows: [
      ['فندق مرخّص (على مستوى البلاد)', 'استقبال الفندق تلقائياً', 'ربط إلكتروني تلقائي للشرطة', 'طلب إيصال من الاستقبال عند الحاجة'],
      ['بكين (غير فندقي)', 'النزيل أو المضيف خلال 24 ساعة', 'بوابة شرطة بكين / NIA 12367', 'مركز الشرطة المحلي (派出所)'],
      ['شنغهاي (غير فندقي)', 'النزيل أو المضيف خلال 24 ساعة', 'Suishenban الدولي / NIA 12367', 'مركز الشرطة المحلي (派出所)'],
      ['قوانغتشو / شنتشن / هانغتشو / تشنغدو', 'النزيل أو المضيف خلال 24 ساعة', 's.nia.gov.cn / 12367 + البوابات المحلية', 'مركز الشرطة المحلي (派出所)'],
      ['بقية مدن البر الصيني', 'النزيل أو المضيف خلال 24 ساعة', 'بوابة NIA s.nia.gov.cn و12367 (وطنياً منذ 2026-09-21)', 'مركز الشرطة · الخط الساخن 12367'],
    ],
    disclaimerHeading: 'مرجع معلوماتي فقط — ليس استشارة قانونية',
    disclaimerBody:
      'ملخص للمادتين 39 و76 من قانون الدخول والخروج الصيني ولا يُعد استشارة قانونية. للحالات الخاصة اتصل بالخط الرسمي NIA 12367.',
    sourceLabels: {
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html':
        'NIA (EN): المادة 39 — التسجيل خلال 24 ساعة',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html':
        'gov.cn (EN): دليل تسجيل إقامة الأجانب',
      'https://en.nia.gov.cn/n147413/c196926/content.html': 'NIA (EN): التسجيل الإلكتروني وخدمة 12367',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html':
        'حكومة شنغهاي (EN): التسجيل الذاتي الإلكتروني',
    },
    relatedHeading: 'هل تحتاج مساعدة ثنائية اللغة مع المضيف أو أرقام الطوارئ؟',
    relatedDesc: 'اطلب المساعدة عبر Go2China Concierge أو طالع دليل أرقام الطوارئ والسفارات.',
    relatedConciergeBtn: 'فتح المساعد ثنائي اللغة Concierge',
    relatedEmergencyGuideBtn: 'دليل أرقام الطوارئ والسفارات',
    faqs: [
      {
        q: 'هل يحتاج نزلاء الفنادق في الصين إلى زيارة مركز الشرطة؟',
        a: 'لا، تتولى الفنادق المرخصة إرسال بيانات جواز السفر تلقائياً للشرطة عند تسجيل الدخول.',
      },
      {
        q: 'ما عقوبة عدم التسجيل خلال 24 ساعة عند الإقامة لدى صديق؟',
        a: 'تنص المادتان 39 و76 على الإنذار وغرامة تصل إلى 2,000 يوان صيني.',
      },
      {
        q: 'هل يغني التسجيل الإلكتروني عن زيارة مركز الشرطة؟',
        a: 'نعم، منذ 21 سبتمبر 2026 أصبح التسجيل الإلكتروني الوطني عبر s.nia.gov.cn و12367 مماثلاً قانونياً للتسجيل الحضوري.',
      },
      {
        q: 'ماذا لو انتقلت من فندق إلى شقة صديق؟',
        a: 'يبدأ التزام التسجيل خلال 24 ساعة فور انتقالك إلى العنوان الخاص الجديد.',
      },
    ],
  },
};
