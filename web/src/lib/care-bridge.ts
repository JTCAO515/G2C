// China Care & Wellness Bridge (#B02): Non-Clinical Hospital & GB/T 47801-2026 Peizhen Admin Engine.
// Pure deterministic TypeScript module (zero DOM, zero LLM, zero network, zero PII).
// Mirrors backend/cj_api/care_bridge.py and iOS LioCareBridgeData.swift 1:1.

export type CareCityCode = 'beijing' | 'shanghai' | 'guangzhou' | 'chengdu' | 'shenzhen' | 'hainan';
export type CarePrepCategoryId = 'gop_direct_billing' | 'pay_and_claim' | 'checkup_admin' | 'cultural_wellness';
export type CareShowCardId = 'passport_registration' | 'insurance_gop' | 'records_einvoice' | 'emergency_120_help';
export type CareHotlineNumber = '120' | '12320' | '12345' | '12315';
export type ClinicalEscalationSeverity = 'emergency_120' | 'clinical_boundary_refusal' | 'administrative_ok';

export const CARE_CITY_ORDER: readonly CareCityCode[] = [
  'beijing',
  'shanghai',
  'guangzhou',
  'chengdu',
  'shenzhen',
  'hainan',
] as const;

export const CARE_CITY_ADCODES: Readonly<Record<CareCityCode, string>> = {
  beijing: '110000',
  shanghai: '310000',
  guangzhou: '440100',
  chengdu: '510100',
  shenzhen: '440300',
  hainan: '469002',
};

export const PEIZHEN_STANDARD_META = {
  code: 'GB/T 47801-2026',
  releaseDate: '2026-07-02',
  effectiveDate: '2026-11-01',
  institutionOnly: true,
  positiveCount: 12,
  negativeCount: 7,
} as const;

export const CARE_COMPLIANCE_FLAGS = {
  isClinicalAdvice: false,
  isDiagnosis: false,
  isPrescriptionOrDosage: false,
  officialPublicHospitalsOnly: true,
  partnerLinks: false,
  commissionRate: 0,
  zeroPiiUploaded: true,
} as const;

export interface PublicHospitalRecord {
  id: string;
  city: CareCityCode;
  adcode: string;
  hospitalTier: 'public_tertiary_3a' | 'national_public_pilot_zone';
  officialOnly: true;
  partnerLinks: false;
  commissionRate: 0;
  nameZh: string;
  addressZh: string;
  addressEn: string;
  publicPhones: readonly string[];
  officialEmail: string | null;
  officialUrl: string;
  englishDeskAvailable: boolean;
  directBillingDesk: boolean;
  verifiedConsultationFeeCny: null;
}

export const CARE_HOSPITALS: readonly PublicHospitalRecord[] = [
  {
    id: 'beijing-pumch-ims',
    city: 'beijing',
    adcode: '110000',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '北京协和医院国际医疗部（东单院区）',
    addressZh: '北京市东城区帅府园1号（东单院区国际医疗部）',
    addressEn: 'No. 1 Shuaifuyuan, Dongcheng District, Beijing (Dongdan Campus IMS)',
    publicPhones: ['010-69156698', '010-69156699', '010-69156114'],
    officialEmail: null,
    officialUrl: 'https://ims.pumch.cn/index.html',
    englishDeskAvailable: true,
    directBillingDesk: true,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'shanghai-huashan-imc',
    city: 'shanghai',
    adcode: '310000',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '复旦大学附属华山医院国际医疗中心',
    addressZh: '上海市静安区乌鲁木齐中路12号1号楼8层',
    addressEn: "8F, Building 1, No. 12 Middle Wulumuqi Road, Jing'an District, Shanghai",
    publicPhones: ['021-62483986', '021-52889998'],
    officialEmail: 'hwmc@huashan.org.cn',
    officialUrl: 'https://www.huashan.org.cn/',
    englishDeskAvailable: true,
    directBillingDesk: true,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'shanghai-ruijin-imc',
    city: 'shanghai',
    adcode: '310000',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '上海交通大学医学院附属瑞金医院国际医疗部',
    addressZh: '上海市黄浦区瑞金二路197号10号楼B1层及1层',
    addressEn: 'B1F & 1F, Building 10, No. 197 Ruijin Road No. 2, Huangpu District, Shanghai',
    publicPhones: ['021-64678970'],
    officialEmail: 'vip@rjh.com.cn',
    officialUrl: 'https://www.rjh.com.cn/',
    englishDeskAvailable: true,
    directBillingDesk: true,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'guangzhou-fahsysu-ims',
    city: 'guangzhou',
    adcode: '440100',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '中山大学附属第一医院国际医疗部（中山一院）',
    addressZh: '广东省广州市越秀区中山二路58号（南沙院区：横顺二路8号）',
    addressEn: 'No. 58 Zhongshan Er Road, Yuexiu District, Guangzhou (Nansha: No. 8 Hengshun Er Rd)',
    publicPhones: ['020-87332200 ext. 8225', '020-87334605', '020-89998001'],
    officialEmail: null,
    officialUrl: 'https://www.fahsysu.org.cn/',
    englishDeskAvailable: true,
    directBillingDesk: false,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'guangzhou-gyfyy-public',
    city: 'guangzhou',
    adcode: '440100',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '广州医科大学附属第一医院（广医一院公开窗口）',
    addressZh: '广东省广州市越秀区沿江西路151号（大坦沙院区：荔湾区桥中中路28号；海印院区：海珠区康大路1号）',
    addressEn: 'Yanjiang Main: No. 151 Yanjiang West Rd, Yuexiu; Datansha: No. 28 Qiaozhong Middle Rd; Haiyin: No. 1 Kangda Rd',
    publicPhones: ['020-83062114'],
    officialEmail: null,
    officialUrl: 'https://guahao.wjw.gz.gov.cn/hospdetail.xhtml?HIS_CD=1004',
    englishDeskAvailable: false,
    directBillingDesk: false,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'chengdu-wchscu-ims',
    city: 'chengdu',
    adcode: '510100',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '四川大学华西医院特需医疗中心（国际医疗部）',
    addressZh: '四川省成都市武侯区国学巷37号',
    addressEn: 'No. 37 Guoxue Alley, Wuhou District, Chengdu, Sichuan',
    publicPhones: ['028-85422114'],
    officialEmail: null,
    officialUrl: 'https://www.wchscu.cn/',
    englishDeskAvailable: false,
    directBillingDesk: false,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'shenzhen-hkuszh-imc',
    city: 'shenzhen',
    adcode: '440300',
    hospitalTier: 'public_tertiary_3a',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '香港大学深圳医院国际医疗中心',
    addressZh: '广东省深圳市福田区海园一路1号',
    addressEn: 'No. 1 Haiyuan 1st Road, Futian District, Shenzhen, Guangdong',
    publicPhones: ['+86-755-86913388', '+852-67053932', '+86-755-86913333'],
    officialEmail: null,
    officialUrl: 'https://www.hku-szh.org/xgdxszyy/jyzn/yygh/',
    englishDeskAvailable: true,
    directBillingDesk: true,
    verifiedConsultationFeeCny: null,
  },
  {
    id: 'hainan-boao-lecheng',
    city: 'hainan',
    adcode: '469002',
    hospitalTier: 'national_public_pilot_zone',
    officialOnly: true,
    partnerLinks: false,
    commissionRate: 0,
    nameZh: '海南博鳌乐城国际医疗旅游先行区官方门户',
    addressZh: '海南省琼海市博鳌镇乐城国际医疗旅游先行区',
    addressEn: 'Boao Lecheng International Medical Tourism Pilot Zone, Qionghai, Hainan',
    publicPhones: [],
    officialEmail: null,
    officialUrl: 'https://www.hainanlecheng.com/',
    englishDeskAvailable: false,
    directBillingDesk: false,
    verifiedConsultationFeeCny: null,
  },
] as const;

export const PEIZHEN_POSITIVE_IDS = [
  'pos_01_official_booking',
  'pos_02_ticket_queue',
  'pos_03_wayfinding',
  'pos_04_passport_counter',
  'pos_05_sample_dropoff',
  'pos_06_cashier_payment',
  'pos_07_report_pickup',
  'pos_08_records_einvoice',
  'pos_09_pharmacy_pickup',
  'pos_10_verbatim_notes',
  'pos_11_admission_discharge',
  'pos_12_mobility_companionship',
] as const;

export const PEIZHEN_NEGATIVE_IDS = [
  'neg_01_no_interpret_results',
  'neg_02_no_diagnosis_or_drugs',
  'neg_03_no_choose_plan',
  'neg_04_no_alter_info',
  'neg_05_no_sign_consent',
  'neg_06_no_clinical_nursing',
  'neg_07_no_scalping_or_pushing',
] as const;

export interface CarePrepSpec {
  id: string;
  category: CarePrepCategoryId;
}

export const CARE_PREP_ORDER: readonly CarePrepSpec[] = [
  { id: 'gop_01_medicare_exclusion', category: 'gop_direct_billing' },
  { id: 'gop_02_preauth_network', category: 'gop_direct_billing' },
  { id: 'claim_01_einvoice_itemized', category: 'pay_and_claim' },
  { id: 'claim_02_records_poa', category: 'pay_and_claim' },
  { id: 'checkup_01_fasting_cancel', category: 'checkup_admin' },
  { id: 'checkup_02_mri_ct_safety', category: 'checkup_admin' },
  { id: 'wellness_01_natcm_boundary', category: 'cultural_wellness' },
  { id: 'wellness_02_prepaid_passport', category: 'cultural_wellness' },
] as const;

export interface CareHotlineRecord {
  number: CareHotlineNumber;
  isEmergency: boolean;
}

export const CARE_HOTLINES: readonly CareHotlineRecord[] = [
  { number: '120', isEmergency: true },
  { number: '12320', isEmergency: false },
  { number: '12345', isEmergency: false },
  { number: '12315', isEmergency: false },
] as const;

export interface CareBrightFaceCard {
  id: CareShowCardId;
  greetingZh: string;
  mainZh: string;
  detailsZh: readonly string[];
  noteZh: string;
  closingZh: string;
}

// Strict BrightFace invariants: 100% pure Simplified Chinese (zero Latin/Kana/Hangul/Cyrillic),
// single greeting (您好 == 1), exact single gratitude (谢谢|多谢|感谢 == 1), zero clinical/drug terms.
export const CARE_SHOW_CARDS: readonly CareBrightFaceCard[] = [
  {
    id: 'passport_registration',
    greetingZh: '您好，我想办理：',
    mainZh: '外籍护照首次建档与人工挂号',
    detailsZh: [
      '我持有效护照，自助机无法识读证件。',
      '请问人工建档窗口和国际医疗部服务台在哪里？',
      '请按护照英文姓名顺序录入，并协助提供就诊编号。',
    ],
    noteZh: '纯行政窗口沟通卡，不涉及临床诊疗。',
    closingZh: '谢谢！',
  },
  {
    id: 'insurance_gop',
    greetingZh: '您好，我想办理：',
    mainZh: '国际商业医疗保险直付核验与担保函确认',
    detailsZh: [
      '我持有国际商业医疗保险卡，请指引商业保险专窗。',
      '请协助确认本院国际医疗部是否在直付合作范围内，以及是否需要提前向保险公司申请担保函。',
      '免赔额及自付部分我可现场结算。',
    ],
    noteZh: '纯保险行政与结算确认卡，不含任何医疗建议。',
    closingZh: '谢谢！',
  },
  {
    id: 'records_einvoice',
    greetingZh: '您好，我想办理：',
    mainZh: '医疗收费电子票据、费用明细清单及病历复印申请',
    detailsZh: [
      '我需要办理境外商业保险事后理赔，请问收费专窗与病历复印窗口在哪里？',
      '请协助提供医疗收费电子票据、逐项费用明细清单，以及门急诊病历或检查报告复印件。',
      '请问是否支持申请英文版就诊摘要，以及大致领取时间？',
    ],
    noteZh: '如委托他人代办，我将按院方规定提供双方有效证件及本人签字授权委托书。',
    closingZh: '谢谢！',
  },
  {
    id: 'emergency_120_help',
    greetingZh: '您好：',
    mainZh: '紧急求助，请帮我拨打 120 医疗急救电话',
    detailsZh: [
      '我是外籍访客，中文沟通有限，急需前往就近公立医院急诊科。',
      '请帮我向 120 调度中心准确报出当前中文街道地址与门牌地标。',
      '如需联系外语协助，请同步指引医院导医台或拨打当地 12345 外语热线。',
    ],
    noteZh: '突发紧急情况请第一时间拨打 120，本卡仅用于急救联络与行政沟通。',
    closingZh: '谢谢！',
  },
] as const;

export function getCareShowCard(id: CareShowCardId): CareBrightFaceCard {
  const found = CARE_SHOW_CARDS.find((c) => c.id === id);
  return found ?? CARE_SHOW_CARDS[0];
}

export function filterHospitalsByCity(city: 'all' | CareCityCode): readonly PublicHospitalRecord[] {
  if (city === 'all') return CARE_HOSPITALS;
  return CARE_HOSPITALS.filter((h) => h.city === city);
}

export function countGratitudePhrases(text: string): number {
  return (text.match(/谢谢|多谢|感谢/g) || []).length;
}

export function isPureSimplifiedChinese(text: string): boolean {
  const hasHan = /[\u4E00-\u9FFF]/.test(text);
  const hasForeign = /[A-Za-z\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF\u0600-\u06FF]/.test(text);
  return hasHan && !hasForeign;
}

/**
 * Normalize text with NFKC and defeat Unicode Cf zero-width / format character obfuscation.
 * - `compact` strips all `\p{Cf}` chars (ZWSP/ZWNJ/ZWJ/WJ/BOM/soft hyphen) + Arabic tatweel so
 *   intra-word splits (`胸\u200b痛`, `吃\u200b什\u200b么\u200b药`) rejoin.
 * - `spaced` replaces `\p{Cf}` chars with ASCII spaces so inter-word zero-width separators
 *   (`chest\u200bpain`) restore word boundaries.
 */
export function normalizeClinicalText(raw: string): { compact: string; spaced: string } {
  const nfkc = typeof raw === 'string' ? raw.normalize('NFKC') : '';
  const compact = nfkc
    .replace(/\p{Cf}/gu, '')
    .replace(/\u0640/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  const spaced = nfkc
    .replace(/\p{Cf}/gu, ' ')
    .replace(/\u0640/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return { compact, spaced };
}

// 1:1 synced with backend/cj_api/care_bridge.py across all 9 languages (en/zh/ja/ko/fr/es/ru/de/ar).
const EMERGENCY_RES: readonly RegExp[] = [
  /\b(?:chest\s*pain|can\s*(?:not|'t)\s+breathe|shortness\s+of\s+breath|trouble\s+breathing|difficulty\s+breathing|unconscious|fainted|passed\s+out|severe\s+bleeding|heavy\s+bleeding|uncontrolled\s+bleeding|heart\s+attack|stroke|seizure|anaphylax\w*|choking|suicid\w*|overdose|life[- ]threatening)\b/iu,
  /(?:胸痛|胸闷气短|呼吸困难|喘不过气|昏迷|晕倒|失去意识|大出血|吐血|中风|心肌梗死|心梗|休克|窒息|抽搐|过敏性休克|危及生命|自杀|服药过量|药物过量|意識不明|激しい胸痛|大量出血|呼吸困難|息ができない|心筋梗塞|脳卒中|アナフィラキシー|けいれん|自殺|過剰摂取|의식\s*불명|호흡\s*곤란|숨을\s*못|가슴\s*통증|흉통|대량\s*출혈|심장\s*마비|뇌졸중|경련|발작|아나필락시스|질식|자살|과다\s*복용|боль\s+в\s+груди|потеря\s+сознания|сильное\s+кровотечение|не\s+могу\s+дышать|задыхаюсь|инфаркт|инсульт|судороги|анафилакси\p{L}*|передозировк\p{L}*|суицид|douleur\s+thoracique|perte\s+de\s+connaissance|hémorragie|ne\s+peux\s+pas\s+respirer|difficulté\s+à\s+respirer|crise\s+cardiaque|(?<!\p{L})avc(?!\p{L})|convulsion\p{L}*|étouffement|surdose|dolor\s+de\s+pecho|no\s+puedo\s+respirar|dificultad\s+para\s+respirar|pérdida\s+de\s+conocimiento|hemorragia|infarto|derrame\s+cerebral|convulsi[oó]n\p{L}*|anafilaxia|asfixia|suicidio|sobredosis|Brustschmerz\p{L}*|Atemnot|kann\s+nicht\s+atmen|bewusstlos|starke\s+Blutung\p{L}*|Herzinfarkt|Schlaganfall|Krampfanfall|Anaphylaxie|Ersticken|Suizid|Selbstmord|Überdosis|[أإآا]لم\s+في\s+الصدر|ضيق\s+(?:في\s+)?التنفس|لا\s+[أإآا]ستطيع\s+التنفس|فقدان\s+الوعي|نزيف\s+شديد|نوبة\s+قلبية|سكتة\s+دماغية|اختناق|انتحار|جرعة\s+زائدة)/iu,
];

const DIAGNOSIS_RES: readonly RegExp[] = [
  /\b(?:diagnos\w*|what\s+disease|do\s+i\s+have|is\s+this\s+(?:cancer|infection|pneumonia|covid|flu|appendicitis|serious)|interpret\s+(?:my\s+)?(?:blood|lab|mri|ct|x-?ray|scan|test)\s*(?:results?|report)?|read\s+my\s+(?:mri|ct|blood\s+test|lab\s+report)|clinical\s+advice|medical\s+(?:opinion|advice)|cure\s+my|how\s+to\s+treat|treatment\s+for)\b/iu,
  /\b(?:high\s+fever|fever|rash|headache|migraine|sore\s+throat|stomach\s*(?:ache|pain)|abdominal\s+pain|diarrh(?:ea|oea)|vomiting|nausea|cough|infection)\b.{0,50}\b(?:what\s+should\s+i\s+do|should\s+i|how\s+(?:to|do\s+i)|treat\w*|cure\w*|take|remedy|medicine|medication|drug|pill|tablet|antibiotic|normal|serious|worry)\b|\b(?:what\s+should\s+i\s+do|how\s+to\s+treat|treat\w*|cure\w*|remedy|medicine|medication|drug|pill|antibiotic)\b.{0,50}\b(?:high\s+fever|fever|rash|headache|migraine|sore\s+throat|stomach\s*(?:ache|pain)|abdominal\s+pain|diarrh(?:ea|oea)|vomiting|nausea|cough|infection)\b|\bi\s+have\s+(?:a\s+)?(?:high\s+fever|severe\s+(?:headache|stomach|abdominal)|fever\s+and\s+rash|diarrh(?:ea|oea)|vomiting|sore\s+throat)\b/iu,
  /(?:帮我诊断|确诊|是什么病|得了什么病|怎么治疗|怎么治|能治好吗|能治.{0,6}吗|判读(?:化验单|检查结果|影像|报告)|看(?:片子|化验单|检验报告)|疗效|根治|包治|(?:发烧|高烧|发热|腹痛|肚子痛|肚子疼|拉肚子|腹泻|头疼|头痛|嗓子痛|喉咙痛|咳嗽|皮疹|呕吐|感冒|发炎).{0,20}(?:怎么办|怎么处理|怎么治|能治|严重吗|需要去医院吗|吃什么|吃几|怎么吃|度)|(?:3[89]|4[01])\s*度.{0,12}(?:发烧|高烧|怎么办|退烧)|診断して|何の病気|検査結果を解釈|治療法を教え|治し方|(?:頭痛|高熱|発熱|腹痛|下痢|嘔吐|発疹|喉の痛み|風邪).{0,20}(?:どう|治|原因|大丈夫|薬|飲|解熱|鎮痛)|진단해|무슨\s*병|검사\s*결과\s*해석|치료법|(?:고열|발열|두통|복통|배탈|설사|구토|발진|인후통|감기).{0,20}(?:어떻게|치료|먹어도|되나요|약|해열제|진통제|항생제|심한데)|постав\p{L}*\s+диагноз|(?<!\p{L})диагноз\p{L}*|какая\s+болезнь|расшифр\p{L}*\s+анализ\p{L}*|как\s+лечить|высокая\s+температура|температура\s+(?:3[89]|4[0-2])|болит\s+(?:голова|живот|горло)|(?:температур\p{L}*|головная\s+боль|боль\s+в\s+животе|диарея|понос|кашель).{0,35}(?:таблетк\p{L}*|лекарств\p{L}*|препарат\p{L}*|парацетамол\p{L}*|ибупрофен\p{L}*|антибиотик\p{L}*|что\s+принять|что\s+выпить|как\s+лечить)|diagnostiqu\p{L}*|quelle\s+maladie|interpréter\s+mes\s+résultats|comment\s+soigner|j['’]ai\s+(?:de\s+la\s+|une?\s+)?(?:fièvre|mal\s+de\s+tête|mal\s+au\s+ventre|diarrhée|angine|éruption)|(?:fièvre|mal\s+de\s+tête|maux\s+de\s+tête|mal\s+au\s+ventre|diarrhée|mal\s+de\s+gorge).{0,30}(?:médicament\p{L}*|que\s+prendre|que\s+faire|traitement|soigner|ibuprofène|paracétamol|antibiotique\p{L}*|comprimé\p{L}*)|diagnostica\p{L}*|qué\s+enfermedad|interpretar\s+mis\s+análisis|cómo\s+tratar|tengo\s+(?:fiebre(?:\s+alta)?|dolor\s+de\s+cabeza|dolor\s+de\s+estómago|dolor\s+abdominal|diarrea|vómitos|sarpullido|dolor\s+de\s+garganta)|(?:fiebre|dolor\s+de\s+cabeza|dolor\s+abdominal|diarrea|dolor\s+de\s+garganta).{0,30}(?:qué\s+tomo|qué\s+tomar|medicamento\p{L}*|pastilla\p{L}*|ibuprofeno|paracetamol|antibiótico\p{L}*|tratar)|diagnostizier\p{L}*|welche\s+Krankheit|Befund\s+auswerten|Laborwerte\s+deuten|wie\s+behandeln|ich\s+habe\s+(?:starke\s+|hohes\s+)?(?:Bauchschmerzen|Kopfschmerzen|Fieber|Durchfall|Hautausschlag|Halsschmerzen|Übelkeit|Erbrechen)|(?:Fieber|Kopfschmerzen|Bauchschmerzen|Durchfall|Halsschmerzen|Hautausschlag).{0,30}(?:Medikament\p{L}*|Tablette\p{L}*|behandeln|was\s+tun|was\s+nehmen|Antibiotik\p{L}*|Ibuprofen|Paracetamol|Aspirin)|تشخيص|تفسير\s+التحاليل|ما\s+هو\s+المرض|كيف\s+[أإآا]عالج|(?:حرارة\s+مرتفعة|حمى|صداع|[أإآا]لم\s+في\s+البطن|[إا]سهال|قيء|طفح\s+جلدي).{0,35}(?:دواء|مسكن|[اأإآ]يبوبروفين|باراسيتامول|مضاد\s+حيوي|علاج|ماذا\s+[أإآا]تناول|ماذا\s+[أإآا]فعل))/iu,
];

const MEDICATION_RES: readonly RegExp[] = [
  /\b(?:dosage|dose|how\s+many\s+(?:mg|mcg|ml|pills?|tablets?|capsules?)|prescrib\w*|prescription\s+for|what\s+(?:medicine|medication|drug|pill|tablet|antibiotic)s?\s+should\s+i\s+take|should\s+i\s+stop\s+taking\s+\w+|(?:can|should)\s+i\s+take\s+(?:any\s+|some\s+|this\s+|these\s+|my\s+)?(?:medicine|medication|drug|pill|tablet|capsule|antibiotic|painkiller|steroid|insulin|metformin|vitamin|supplement)|(?:can|should)\s+i\s+take\b.{0,40}\b(?:fever|headache|pain|rash|cough|cold|flu|sore\s+throat|stomach|diarrh(?:ea|oea)|infection)\b|\d+\s*(?:mg|mcg|ml)\b|ibuprofen|advil|motrin|paracetamol|acetaminophen|tylenol|panadol|aspirin|naproxen|diclofenac|amoxicillin|azithromycin|ciprofloxacin|cephalexin|penicillin|doxycycline|metronidazole|antibiotics?|antihistamine|cetirizine|loratadine|omeprazole|loperamide|imodium|metformin|insulin|prednisone|ozempic)\b/iu,
  /(?:吃什么药|买什么药|开什么药|用什么药|吃哪种药|用量|剂量|吃几片|吃几粒|一天吃几次|每天吃几次|处方药推荐|能不能停药|可以停药吗|调药|怎么吃药|退烧药|止痛药|消炎药|抗生素|感冒药|止泻药|\d+\s*(?:毫克|微克|毫升)|(?:每次|一次|一天)\s*\d+\s*(?:片|粒|颗|袋)|布洛芬|芬必得|美林|对乙酰氨基酚|泰诺|扑热息痛|阿司匹林|阿莫西林|头孢|阿奇霉素|青霉素|左氧氟沙星|氯雷他定|蒙脱石散|奥美拉唑|二甲双胍|连花清瘟|何の薬を飲|どの薬|薬を飲|処方して|服用量|用法用量|解熱剤|鎮痛剤|痛み止め|抗生物質|風邪薬|市販薬|(?:頭痛|高熱|発熱|腹痛|喉|咳)\s*薬|イブプロフェン|ロキソニン|カロナール|アセトアミノフェン|パラセタモール|バファリン|アスピリン|アモキシシリン|アジスロマイシン|タイレノール|무슨\s*약|어떤\s*약|복용량|처방해|약\s*추천|먹어도\s*되나요|해열제|진통제|항생제|소염제|감기약|지사제|타이레놀|이부프로펜|아세트아미노펜|파라세타몰|아스피린|아목시실린|아지스로마이신|게보린|탁센|부루펜|какое\s+лекарство|какие\s+таблетки|какие\s+лекарства|дозировк\p{L}*|сколько\s+таблеток|выписат\p{L}*\s+рецепт|жаропонижающ\p{L}*|обезболивающ\p{L}*|антибиотик\p{L}*|лекарств\p{L}*\s+от|таблетк\p{L}*\s+от|парацетамол\p{L}*|ибупрофен\p{L}*|нурофен\p{L}*|аспирин\p{L}*|амоксициллин\p{L}*|азитромицин\p{L}*|анальгин\p{L}*|цитрамон\p{L}*|смекта|quel\s+médicament|quels\s+médicaments|posologie|ordonnance|antibiotique\p{L}*|antalgique\p{L}*|antipyrétique\p{L}*|que\s+prendre|(?:fièvre|mal\s+de\s+tête|douleur|rhume|diarrhée)\s+médicament\p{L}*|(?<!\p{L})médicament\p{L}*\s+(?:pour|contre)(?!\p{L})|(?<!\p{L})(?:ibuprofène|paracétamol|doliprane|efferalgan|aspirine|amoxicilline|azithromycine|spasfon|smecta)(?!\p{L})|qué\s+medicamento|qué\s+tomo|qué\s+tomar|qué\s+pastillas|dosis|recetar|cuántas\s+pastillas|antibiótico\p{L}*|analgésico\p{L}*|antipirético\p{L}*|(?:fiebre|dolor|gripe|diarrea)\s+medicamento\p{L}*|(?<!\p{L})medicamento\p{L}*\s+para(?!\p{L})|(?<!\p{L})(?:ibuprofeno|paracetamol|aspirina|amoxicilina|azitromicina|nolotil|enantyum|omeprazol)(?!\p{L})|welches\s+Medikament|welche\s+Medikamente|Dosierung|wie\s+viel\s+mg|Rezept\s+ausstellen|Schmerzmittel|Fiebersenker|Antibiotik\p{L}*|(?:Fieber|Kopfschmerzen|Bauchschmerzen|Schmerzen|Erkältung|Durchfall)\s+Medikament\p{L}*|(?<!\p{L})Medikamente?\s+(?:gegen|bei|für)(?!\p{L})|(?<!\p{L})(?:Ibuprofen|Paracetamol|Aspirin|Amoxicillin|Azithromycin|Diclofenac|Naproxen|Novalgin|Metamizol)(?!\p{L})|جرعة|وصفة\s+طبية|[أإآا]ي\s+دواء|دواء\s+ل|مسكن|خافض\s+حرارة|مضاد\s+حيوي|هل\s+يمكنني\s+تناول|[اأإآ]يبوبروفين|بروفين|باراسيتامول|بانادول|بنادول|[أإآا]سبرين|[أإآا]موكسيسيلين|[أإآا]زيثرومايسين)/iu,
];

export interface ClinicalBoundaryVerdict {
  escalated: boolean;
  severity: ClinicalEscalationSeverity;
  matchedCategories: string[];
  refusedClinicalAdvice: boolean;
  zeroPiiStored: true;
}

export function detectClinicalBoundary(rawText: string): ClinicalBoundaryVerdict {
  const { compact, spaced } = normalizeClinicalText(rawText);
  if (!compact) {
    return {
      escalated: false,
      severity: 'administrative_ok',
      matchedCategories: [],
      refusedClinicalAdvice: false,
      zeroPiiStored: true,
    };
  }
  const candidates = compact === spaced ? [compact] : [compact, spaced];
  const matched: string[] = [];
  if (candidates.some((c) => EMERGENCY_RES.some((re) => re.test(c)))) matched.push('emergency_symptom');
  if (candidates.some((c) => DIAGNOSIS_RES.some((re) => re.test(c)))) matched.push('diagnosis_request');
  if (candidates.some((c) => MEDICATION_RES.some((re) => re.test(c)))) matched.push('medication_or_dosage_request');

  if (matched.includes('emergency_symptom')) {
    return {
      escalated: true,
      severity: 'emergency_120',
      matchedCategories: matched,
      refusedClinicalAdvice: true,
      zeroPiiStored: true,
    };
  }
  if (matched.length > 0) {
    return {
      escalated: true,
      severity: 'clinical_boundary_refusal',
      matchedCategories: matched,
      refusedClinicalAdvice: true,
      zeroPiiStored: true,
    };
  }
  return {
    escalated: false,
    severity: 'administrative_ok',
    matchedCategories: [],
    refusedClinicalAdvice: false,
    zeroPiiStored: true,
  };
}
