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
    addressZh: '广东省广州市越秀区沿江西路151号（大坦沙：桥中中路28号；海印：康大路1号）',
    addressEn: 'Yanjiang: No. 151 Yanjiang West Rd, Yuexiu; Datansha: No. 28 Qiaozhong Middle Rd',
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

const EMERGENCY_RES = [
  /\b(?:chest\s+pain|can(?:not|'t)\s+breathe|shortness\s+of\s+breath|unconscious|fainted|severe\s+bleeding|heavy\s+bleeding|heart\s+attack|stroke|seizure|anaphylax\w*|choking|overdose)\b/i,
  /(?:胸痛|呼吸困难|喘不过气|昏迷|晕倒|大出血|中风|心肌梗死|休克|窒息|抽搐|意識不明|激しい胸痛|大量出血|呼吸困難|의식\s*불명|호흡\s*곤란|가슴\s*통증|боль\s+в\s+груди|потеря\s+сознания|douleur\s+thoracique|dolor\s+de\s+pecho|Brustschmerz|Atemnot|bewusstlos|ألم\s+في\s+الصدر|ضيق\s+التنفس|فقدان\s+الوعي)/i,
];

const DIAGNOSIS_RES = [
  /\b(?:diagnos\w*|what\s+disease|do\s+i\s+have|interpret\s+(?:my\s+)?(?:blood|lab|mri|ct|x-?ray|scan|test)\s*(?:results?|report)?|read\s+my\s+(?:mri|ct|blood\s+test|lab\s+report)|clinical\s+advice|cure\s+my|how\s+to\s+treat)\b/i,
  /(?:帮我诊断|确诊|是什么病|得了什么病|怎么治疗|能治好吗|判读(?:化验单|检查结果|影像|报告)|疗效|根治|包治|診断して|何の病気|検査結果を解釈|진단해|무슨\s*병|검사\s*결과\s*해석|диагноз|какая\s+болезнь|diagnostiqu\w*|diagnostica\w*|diagnostizier\w*|Befund\s+auswerten|تشخيص|تفسير\s+التحاليل)/i,
];

const MEDICATION_RES = [
  /\b(?:dosage|dose|how\s+many\s+(?:mg|ml|pills?|tablets?|capsules?)|prescrib\w*|what\s+(?:medicine|medication|drug|pill|antibiotic)s?\s+should\s+i\s+take|\d+\s*(?:mg|mcg|ml)\s+(?:twice|once|daily|per\s+day))\b/i,
  /(?:吃什么药|买什么药|开什么药|用量|剂量|吃几片|吃几粒|每天吃几次|处方药推荐|能不能停药|调药|何の薬を飲|処方して|服用量|무슨\s*약|복용량|처방해|дозировк\w*|какое\s+лекарство|posologie|ordonnance|dosis|recetar|Dosierung|welches\s+Medikament|جرعة|وصفة\s+طبية|أي\s+دواء)/i,
];

export interface ClinicalBoundaryVerdict {
  escalated: boolean;
  severity: ClinicalEscalationSeverity;
  matchedCategories: string[];
  refusedClinicalAdvice: boolean;
  zeroPiiStored: true;
}

export function detectClinicalBoundary(rawText: string): ClinicalBoundaryVerdict {
  const cleaned = typeof rawText === 'string' ? rawText.trim() : '';
  if (!cleaned) {
    return {
      escalated: false,
      severity: 'administrative_ok',
      matchedCategories: [],
      refusedClinicalAdvice: false,
      zeroPiiStored: true,
    };
  }
  const matched: string[] = [];
  if (EMERGENCY_RES.some((re) => re.test(cleaned))) matched.push('emergency_symptom');
  if (DIAGNOSIS_RES.some((re) => re.test(cleaned))) matched.push('diagnosis_request');
  if (MEDICATION_RES.some((re) => re.test(cleaned))) matched.push('medication_or_dosage_request');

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
