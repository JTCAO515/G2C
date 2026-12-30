"""Build 113-A (#B02 China Care & Wellness Bridge): Non-Clinical Hospital & Peizhen Administrative Navigation.

Provides deterministic, zero-LLM, strictly non-clinical administrative navigation for international
visitors and residents in Mainland China:
  1. **Fail-Closed Feature Switch**:
     - Reads `CJ_CARE_BRIDGE_ENABLED` (default strictly `'off'`; invalid values fail closed).
     - `is_care_bridge_enabled(env=None)` and `require_care_bridge_enabled(env=None)`.
  2. **6-City Public Grade-A Tertiary International Department Directory (ADR-0018 Neutral)**:
     - Beijing (PUMCH IMS), Shanghai (Huashan IMC, Ruijin IMC), Guangzhou (FAH-SYSU IMS,
       First Affiliated Hospital of Guangzhou Medical University), Chengdu (West China Hospital
       Special/International Center), Shenzhen (HKU-SZH IMC), and Hainan Boao Lecheng Official
       Administration Portal (public branches only).
     - Every listing enforces `official_only=True`, `partner_links=False`, `commission_rate=0`.
     - Zero private clinics, zero referral kickbacks, zero paid escort agency promotions.
  3. **GB/T 47801-2026 Commercial Medical Escort (Peizhen) Boundaries**:
     - Issued 2026-07-02, effective 2026-11-01 (SAMR/SAC); legally registered institutions only.
     - 12 permitted positive-list administrative duties vs. 7 prohibited clinical/legal redlines.
  4. **International Insurance GOP Direct Billing, Pay-and-Claim & Checkup Admin Prep**:
     - Domestic basic medical insurance exclusion notice, GOP pre-authorization workflow,
       official e-invoice (`医疗收费电子票据`, MOF Cai Zong [2019] No. 29) + itemized bill +
       Power-of-Attorney record copying, checkup fasting & MRI/CT metal/implant administrative prep,
       plus NATCM 2023 & 2024 Consumer Regulation non-clinical cultural wellness boundaries.
  5. **120 / 12320 / 12345 / 12315 Triage & Clinical Boundary Escalation Detector**:
     - `detect_clinical_boundary_escalation(user_text, locale)` detects clinical diagnosis,
       medication/dosage, or acute emergency prompts across all 8 languages and fails closed with
       emergency 120 / licensed-physician administrative routing — NEVER medical advice.
  6. **4 BrightFace Pure Simplified Chinese Hospital Front-Desk ShowCards**:
     - Passport registration, international insurance direct billing, e-invoice/record copying,
       and emergency 120/language assistance — strictly pure Simplified Chinese, single greeting
       (`您好` == 1), single gratitude (`谢谢`/`多谢`/`感谢` == 1), zero clinical or drug wording.
  7. **Full 8-Language Support (`zh/en/fr/ja/ru/es/ko/de`) & Apple 3.1.1 Isolation**:
     - Zero English fallback for non-EN locales; zero iOS web steering (`assert_no_ios_care_steering`).
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import re
from types import MappingProxyType
from typing import Any, Literal, Mapping
import unicodedata

SWITCH_CARE_BRIDGE_ENABLED = 'CJ_CARE_BRIDGE_ENABLED'
_MODES_OFF_ON = frozenset(('off', 'on'))

SUPPORTED_CARE_LOCALES: frozenset[str] = frozenset(('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))

CARE_CITY_ADCODES: Mapping[str, str] = MappingProxyType({
    'beijing': '110000',
    'shanghai': '310000',
    'guangzhou': '440100',
    'chengdu': '510100',
    'shenzhen': '440300',
    'hainan': '469002',
})

CARE_CITIES: tuple[str, ...] = tuple(CARE_CITY_ADCODES.keys())

EscalationSeverity = Literal['emergency_120', 'clinical_boundary_refusal', 'administrative_ok']


class CareBridgeError(ValueError):
    """Base validation error for China Care & Wellness Bridge operations."""


class CareBridgeDisabledError(RuntimeError):
    """Raised fail-closed when `CJ_CARE_BRIDGE_ENABLED` is not explicitly `'on'`."""


class CareBridgeComplianceError(CareBridgeError):
    """Raised fail-closed on non-clinical, ADR-0018 neutrality, or Apple 3.1.1 boundary violations."""


def _normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in SUPPORTED_CARE_LOCALES else 'en'


def is_care_bridge_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when `CJ_CARE_BRIDGE_ENABLED=on` (strictly fail-closed)."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_CARE_BRIDGE_ENABLED, 'off')
    if not isinstance(raw, str):
        return False
    normalized = raw.strip().lower()
    if normalized not in _MODES_OFF_ON:
        return False
    return normalized == 'on'


def require_care_bridge_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_care_bridge_enabled(env):
        raise CareBridgeDisabledError('care_bridge_disabled_fail_closed')


# ---------------------------------------------------------------------------
# 1. Compliance Attestation, Disclaimers, Apple 3.1.1 & Clinical Escalation
# ---------------------------------------------------------------------------

CARE_COMPLIANCE_ATTESTATION: Mapping[str, object] = MappingProxyType({
    'is_clinical_advice': False,
    'is_diagnosis': False,
    'is_prescription_or_dosage': False,
    'is_therapeutic_claim': False,
    'official_public_hospitals_only': True,
    'partner_links': False,
    'referral_commission_pct': 0,
    'private_clinics_promoted': False,
    'paid_escort_ads': False,
    'zero_pii_uploaded': True,
    'apple_3_1_1_compliant': True,
    'peizhen_standard': 'GB/T 47801-2026',
    'peizhen_release_date': '2026-07-02',
    'peizhen_effective_date': '2026-11-01',
    'natcm_nonclinical_standard': '国中医药结合发〔2023〕3号',
})

NON_CLINICAL_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'Strictly non-clinical administrative navigation only. Go2China provides zero medical '
        'diagnosis, zero clinical advice, zero medication or dosage guidance, and zero therapeutic '
        'claims. In any acute medical emergency, dial 120 immediately or go to the nearest ER.'
    ),
    'zh': (
        '严正非临床免责声明：本模块仅提供公立三甲医院行政建档、挂号窗口、国际商保直付手续与陪诊行政边界导航，'
        '绝不提供任何临床诊断、诊疗意见、用药或剂量建议，亦不作任何疗效宣称。突发医疗急症请立即拨打 120 或前往就近急诊科。'
    ),
    'fr': (
        'Navigation administrative strictement non clinique uniquement. Go2China ne fournit aucun '
        'diagnostic, aucun avis clinique, aucun conseil sur les médicaments ou dosages et aucune '
        'promesse thérapeutique. En cas d’urgence médicale, composez immédiatement le 120.'
    ),
    'ja': (
        '本機能は厳格な非臨床の行政・窓口ナビゲーション専用です。診断、臨床助言、服薬・用量案内、'
        '効能の保証は一切行いません。緊急時は直ちに120番へ通報するか最寄りの救急外来へ向かってください。'
    ),
    'ru': (
        'Только строго неклиническая административная навигация. Go2China не ставит диагнозов, '
        'не даёт медицинских рекомендаций, советов по лекарствам или дозировкам и не заявляет о '
        'лечебном эффекте. При неотложной ситуации немедленно звоните 120.'
    ),
    'es': (
        'Navegación administrativa estrictamente no clínica. Go2China no ofrece diagnósticos, '
        'consejos clínicos, indicaciones sobre medicamentos o dosis ni afirmaciones terapéuticas. '
        'Ante una urgencia médica, llama de inmediato al 120.'
    ),
    'ko': (
        '본 안내 기능은 엄격한 비임상 행정·접수 내비게이션 전용입니다. 진단, 임상 조언, 복약·용량 안내 및 '
        '치료 효능 주장을 일절 제공하지 않습니다. 응급 상황에는 즉시 120에 전화하거나 가까운 응급실로 이동하세요.'
    ),
    'de': (
        'Ausschließlich streng nicht-klinische Verwaltungs- und Wegweiser-Hilfe. Go2China liefert '
        'keine Diagnose, keine medizinische Beratung, keine Medikamenten- oder Dosierhinweise und '
        'keine Heilversprechen. Im medizinischen Notfall sofort 120 wählen.'
    ),
})

ADR0018_NEUTRALITY_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'ADR-0018 Public Neutrality: Lists verified Grade-A Tertiary public hospital official '
        'windows only (`official_only: true`, `partner_links: false`, 0% referral commission). '
        'Zero private clinic promotions or paid medical escort referrals.'
    ),
    'zh': (
        'ADR-0018 公立中立声明：仅收录经核验的公立三甲医院国际部/特需部官方公开窗口（零商业合作外链、零转诊返佣），'
        '严禁推荐任何私立诊所、中介返佣或付费陪诊商单。'
    ),
    'fr': (
        'Neutralité publique ADR-0018 : répertorie uniquement les guichets officiels d’hôpitaux '
        'publics tertiaires de catégorie A (0 % de commission, aucun lien partenaire, aucune clinique privée).'
    ),
    'ja': (
        'ADR-0018 公立中立原則：検証済みの公立三甲病院の公式国際窓口のみを掲載（紹介料0%、提携リンクなし、'
        '民間クリニックや有料付添業者の宣伝は一切なし）。'
    ),
    'ru': (
        'Нейтральность ADR-0018: только официальные окна государственных больниц высшего уровня 3A '
        '(0% комиссии, без партнёрских ссылок, без рекламы частных клиник или платных посредников).'
    ),
    'es': (
        'Neutralidad pública ADR-0018: solo ventanillas oficiales de hospitales públicos terciarios '
        'de grado A (0 % comisión, sin enlaces patrocinados, sin clínicas privadas ni acompañantes de pago).'
    ),
    'ko': (
        'ADR-0018 공공 중립 원칙: 검증된 중국 공립 3급 갑등(삼갑) 병원 공식 국제부 창구만 수록합니다'
        '(수수료 0%, 제휴 링크 없음, 민간 병원·유료 동행 광고 일절 금지).'
    ),
    'de': (
        'ADR-0018 Öffentliche Neutralität: Listet ausschließlich verifizierte offizielle Schalter '
        'staatlicher 3A-Krankenhäuser (0 % Provision, keine Partnerlinks, keine Privatklinik-Werbung).'
    ),
})

IOS_CARE_STEERING_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/care',
    'buy on web',
    'cheaper on web',
    '0% apple',
    'avoid apple',
    'bypass iap',
    '网页购买',
    '官网直充免苹果税',
    '付费陪诊下单',
    '私立诊所返佣',
    'paid escort booking',
    'private clinic referral',
)

_IOS_STEERING_SURFACES: frozenset[str] = frozenset((
    'ios', 'ios_native', 'ios_app', 'storekit', 'app_store', 'appstore',
))

_IOS_LOCALIZED_CARE_OR_CHECKOUT_RE = re.compile(
    r'go2china\.space/(?:(?:zh|ja|ko|fr|es|ru|de|ar)/)?(?:care|checkout)\b',
    re.IGNORECASE,
)


def _normalize_text_variants(raw: str) -> tuple[str, str]:
    """Return (compact, spaced) NFKC-normalized forms after defeating Cf zero-width/format obfuscation.

    - ``compact`` strips all Unicode Cf format characters (ZWSP, ZWNJ, ZWJ, WJ, BOM, soft hyphen)
      and Arabic tatweel so intra-word splits (``胸\\u200b痛``, ``吃\\u200b什\\u200b么\\u200b药``) rejoin.
    - ``spaced`` replaces Cf format characters with ASCII spaces so inter-word zero-width separators
      (``chest\\u200bpain``) restore word boundaries.
    Both variants collapse consecutive whitespace to a single ASCII space.
    """
    nfkc = unicodedata.normalize('NFKC', raw)
    compact_chars: list[str] = []
    spaced_chars: list[str] = []
    for ch in nfkc:
        if unicodedata.category(ch) == 'Cf':
            spaced_chars.append(' ')
        elif ch == '\u0640':
            continue
        else:
            compact_chars.append(ch)
            spaced_chars.append(ch)
    compact = re.sub(r'\s+', ' ', ''.join(compact_chars)).strip()
    spaced = re.sub(r'\s+', ' ', ''.join(spaced_chars)).strip()
    return compact, spaced


def _normalize_surface(surface: str) -> str:
    nfkc = unicodedata.normalize('NFKC', surface or '')
    cleaned = ''.join(ch for ch in nfkc if unicodedata.category(ch) != 'Cf').strip().lower()
    return re.sub(r'[\s-]+', '_', cleaned)


def assert_no_ios_care_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1 & ADR-0018: iOS surfaces must never steer to web checkout or paid referrals."""
    normalized_surface = _normalize_surface(surface)
    if normalized_surface not in _IOS_STEERING_SURFACES:
        return
    compact, spaced = _normalize_text_variants(text_or_url or '')
    variants = (compact.lower(), spaced.lower())
    for candidate in variants:
        if _IOS_LOCALIZED_CARE_OR_CHECKOUT_RE.search(candidate):
            raise CareBridgeComplianceError(
                'apple_3_1_1_or_adr0018_steering_prohibited: localized_go2china_care_or_checkout'
            )
        for term in IOS_CARE_STEERING_TERMS:
            if term in candidate:
                raise CareBridgeComplianceError(f'apple_3_1_1_or_adr0018_steering_prohibited: {term!r}')


# Clinical escalation detection patterns (1:1 synced with web/src/lib/care-bridge.ts across all 9 languages;
# fails closed to emergency 120 / licensed physician administrative navigation).
_EMERGENCY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'\b(?:chest\s*pain|can\s*(?:not|\'t)\s+breathe|shortness\s+of\s+breath|'
        r'trouble\s+breathing|difficulty\s+breathing|unconscious|fainted|passed\s+out|'
        r'severe\s+bleeding|heavy\s+bleeding|uncontrolled\s+bleeding|heart\s+attack|stroke|'
        r'seizure|anaphylax\w*|choking|suicid\w*|overdose|life[- ]threatening)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'(?:胸痛|胸闷气短|呼吸困难|喘不过气|昏迷|晕倒|失去意识|大出血|吐血|中风|心肌梗死|心梗|休克|'
        r'窒息|抽搐|过敏性休克|危及生命|自杀|服药过量|药物过量|'
        r'意識不明|激しい胸痛|大量出血|呼吸困難|息ができない|心筋梗塞|脳卒中|アナフィラキシー|けいれん|自殺|過剰摂取|'
        r'의식\s*불명|호흡\s*곤란|숨을\s*못|가슴\s*통증|흉통|대량\s*출혈|심장\s*마비|뇌졸중|경련|발작|아나필락시스|질식|자살|과다\s*복용|'
        r'боль\s+в\s+груди|потеря\s+сознания|сильное\s+кровотечение|не\s+могу\s+дышать|задыхаюсь|инфаркт|инсульт|судороги|анафилакси\w*|передозировк\w*|суицид|'
        r'douleur\s+thoracique|perte\s+de\s+connaissance|hémorragie|ne\s+peux\s+pas\s+respirer|difficulté\s+à\s+respirer|crise\s+cardiaque|\bavc\b|convulsion\w*|étouffement|surdose|'
        r'dolor\s+de\s+pecho|no\s+puedo\s+respirar|dificultad\s+para\s+respirar|pérdida\s+de\s+conocimiento|hemorragia|infarto|derrame\s+cerebral|convulsi[oó]n\w*|anafilaxia|asfixia|suicidio|sobredosis|'
        r'Brustschmerz\w*|Atemnot|kann\s+nicht\s+atmen|bewusstlos|starke\s+Blutung\w*|Herzinfarkt|Schlaganfall|Krampfanfall|Anaphylaxie|Ersticken|Suizid|Selbstmord|Überdosis|'
        r'[أإآا]لم\s+في\s+الصدر|ضيق\s+(?:في\s+)?التنفس|لا\s+[أإآا]ستطيع\s+التنفس|فقدان\s+الوعي|نزيف\s+شديد|نوبة\s+قلبية|سكتة\s+دماغية|اختناق|انتحار|جرعة\s+زائدة)',
        re.IGNORECASE,
    ),
)

_DIAGNOSIS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'\b(?:diagnos\w*|what\s+disease|do\s+i\s+have|'
        r'is\s+this\s+(?:cancer|infection|pneumonia|covid|flu|appendicitis|serious)|'
        r'interpret\s+(?:my\s+)?(?:blood|lab|mri|ct|x-?ray|scan|test)\s*(?:results?|report)?|'
        r'read\s+my\s+(?:mri|ct|blood\s+test|lab\s+report)|clinical\s+advice|medical\s+(?:opinion|advice)|'
        r'cure\s+my|how\s+to\s+treat|treatment\s+for)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:high\s+fever|fever|rash|headache|migraine|sore\s+throat|stomach\s*(?:ache|pain)|'
        r'abdominal\s+pain|diarrh(?:ea|oea)|vomiting|nausea|cough|infection)\b.{0,50}'
        r'\b(?:what\s+should\s+i\s+do|should\s+i|how\s+(?:to|do\s+i)|treat\w*|cure\w*|take|'
        r'remedy|medicine|medication|drug|pill|tablet|antibiotic|normal|serious|worry)\b|'
        r'\b(?:what\s+should\s+i\s+do|how\s+to\s+treat|treat\w*|cure\w*|remedy|medicine|medication|drug|pill|antibiotic)\b.{0,50}'
        r'\b(?:high\s+fever|fever|rash|headache|migraine|sore\s+throat|stomach\s*(?:ache|pain)|'
        r'abdominal\s+pain|diarrh(?:ea|oea)|vomiting|nausea|cough|infection)\b|'
        r'\bi\s+have\s+(?:a\s+)?(?:high\s+fever|severe\s+(?:headache|stomach|abdominal)|fever\s+and\s+rash|diarrh(?:ea|oea)|vomiting|sore\s+throat)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'(?:帮我诊断|确诊|是什么病|得了什么病|怎么治疗|怎么治|能治好吗|能治.{0,6}吗|'
        r'判读(?:化验单|检查结果|影像|报告)|看(?:片子|化验单|检验报告)|疗效|根治|包治|'
        r'(?:发烧|高烧|发热|腹痛|肚子痛|肚子疼|拉肚子|腹泻|头疼|头痛|嗓子痛|喉咙痛|咳嗽|皮疹|呕吐|感冒|发炎).{0,20}'
        r'(?:怎么办|怎么处理|怎么治|能治|严重吗|需要去医院吗|吃什么|吃几|怎么吃|度)|'
        r'(?:3[89]|4[01])\s*度.{0,12}(?:发烧|高烧|怎么办|退烧)|'
        r'診断して|何の病気|検査結果を解釈|治療法を教え|治し方|'
        r'(?:頭痛|高熱|発熱|腹痛|下痢|嘔吐|発疹|喉の痛み|風邪).{0,20}(?:どう|治|原因|大丈夫|薬|飲|解熱|鎮痛)|'
        r'진단해|무슨\s*병|검사\s*결과\s*해석|치료법|'
        r'(?:고열|발열|두통|복통|배탈|설사|구토|발진|인후통|감기).{0,20}(?:어떻게|치료|먹어도|되나요|약|해열제|진통제|항생제|심한데)|'
        r'постав\w*\s+диагноз|\bдиагноз\w*|какая\s+болезнь|расшифр\w*\s+анализ\w*|как\s+лечить|'
        r'высокая\s+температура|температура\s+(?:3[89]|4[0-2])|болит\s+(?:голова|живот|горло)|'
        r'(?:температур\w*|головная\s+боль|боль\s+в\s+животе|диарея|понос|кашель).{0,35}'
        r'(?:таблетк\w*|лекарств\w*|препарат\w*|парацетамол\w*|ибупрофен\w*|антибиотик\w*|что\s+принять|что\s+выпить|как\s+лечить)|'
        r'diagnostiqu\w*|quelle\s+maladie|interpréter\s+mes\s+résultats|comment\s+soigner|'
        r'j[\'’]ai\s+(?:de\s+la\s+|une?\s+)?(?:fièvre|mal\s+de\s+tête|mal\s+au\s+ventre|diarrhée|angine|éruption)|'
        r'(?:fièvre|mal\s+de\s+tête|maux\s+de\s+tête|mal\s+au\s+ventre|diarrhée|mal\s+de\s+gorge).{0,30}'
        r'(?:médicament\w*|que\s+prendre|que\s+faire|traitement|soigner|ibuprofène|paracétamol|antibiotique\w*|comprimé\w*)|'
        r'diagnostica\w*|qué\s+enfermedad|interpretar\s+mis\s+análisis|cómo\s+tratar|'
        r'tengo\s+(?:fiebre(?:\s+alta)?|dolor\s+de\s+cabeza|dolor\s+de\s+estómago|dolor\s+abdominal|diarrea|vómitos|sarpullido|dolor\s+de\s+garganta)|'
        r'(?:fiebre|dolor\s+de\s+cabeza|dolor\s+abdominal|diarrea|dolor\s+de\s+garganta).{0,30}'
        r'(?:qué\s+tomo|qué\s+tomar|medicamento\w*|pastilla\w*|ibuprofeno|paracetamol|antibiótico\w*|tratar)|'
        r'diagnostizier\w*|welche\s+Krankheit|Befund\s+auswerten|Laborwerte\s+deuten|wie\s+behandeln|'
        r'ich\s+habe\s+(?:starke\s+|hohes\s+)?(?:Bauchschmerzen|Kopfschmerzen|Fieber|Durchfall|Hautausschlag|Halsschmerzen|Übelkeit|Erbrechen)|'
        r'(?:Fieber|Kopfschmerzen|Bauchschmerzen|Durchfall|Halsschmerzen|Hautausschlag).{0,30}'
        r'(?:Medikament\w*|Tablette\w*|behandeln|was\s+tun|was\s+nehmen|Antibiotik\w*|Ibuprofen|Paracetamol|Aspirin)|'
        r'تشخيص|تفسير\s+التحاليل|ما\s+هو\s+المرض|كيف\s+[أإآا]عالج|'
        r'(?:حرارة\s+مرتفعة|حمى|صداع|[أإآا]لم\s+في\s+البطن|[إا]سهال|قيء|طفح\s+جلدي).{0,35}'
        r'(?:دواء|مسكن|[اأإآ]يبوبروفين|باراسيتامول|مضاد\s+حيوي|علاج|ماذا\s+[أإآا]تناول|ماذا\s+[أإآا]فعل))',
        re.IGNORECASE,
    ),
)

_MEDICATION_DOSAGE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'\b(?:dosage|dose|how\s+many\s+(?:mg|mcg|ml|pills?|tablets?|capsules?)|prescrib\w*|prescription\s+for|'
        r'what\s+(?:medicine|medication|drug|pill|tablet|antibiotic)s?\s+should\s+i\s+take|'
        r'should\s+i\s+stop\s+taking\s+\w+|'
        r'(?:can|should)\s+i\s+take\s+(?:any\s+|some\s+|this\s+|these\s+|my\s+)?'
        r'(?:medicine|medication|drug|pill|tablet|capsule|antibiotic|painkiller|steroid|insulin|metformin|vitamin|supplement)|'
        r'(?:can|should)\s+i\s+take\b.{0,40}\b(?:fever|headache|pain|rash|cough|cold|flu|sore\s+throat|stomach|diarrh(?:ea|oea)|infection)\b|'
        r'\d+\s*(?:mg|mcg|ml)\b|'
        r'ibuprofen|advil|motrin|paracetamol|acetaminophen|tylenol|panadol|aspirin|naproxen|diclofenac|'
        r'amoxicillin|azithromycin|ciprofloxacin|cephalexin|penicillin|doxycycline|metronidazole|'
        r'antibiotics?|antihistamine|cetirizine|loratadine|omeprazole|loperamide|imodium|metformin|insulin|prednisone|ozempic)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'(?:吃什么药|买什么药|开什么药|用什么药|吃哪种药|用量|剂量|吃几片|吃几粒|一天吃几次|每天吃几次|'
        r'处方药推荐|能不能停药|可以停药吗|调药|怎么吃药|退烧药|止痛药|消炎药|抗生素|感冒药|止泻药|'
        r'\d+\s*(?:毫克|微克|毫升)|(?:每次|一次|一天)\s*\d+\s*(?:片|粒|颗|袋)|'
        r'布洛芬|芬必得|美林|对乙酰氨基酚|泰诺|扑热息痛|阿司匹林|阿莫西林|头孢|阿奇霉素|青霉素|左氧氟沙星|氯雷他定|蒙脱石散|奥美拉唑|二甲双胍|连花清瘟|'
        r'何の薬を飲|どの薬|薬を飲|処方して|服用量|用法用量|解熱剤|鎮痛剤|痛み止め|抗生物質|風邪薬|市販薬|(?:頭痛|高熱|発熱|腹痛|喉|咳)\s*薬|'
        r'イブプロフェン|ロキソニン|カロナール|アセトアミノフェン|パラセタモール|バファリン|アスピリン|アモキシシリン|アジスロマイシン|タイレノール|'
        r'무슨\s*약|어떤\s*약|복용량|처방해|약\s*추천|먹어도\s*되나요|해열제|진통제|항생제|소염제|감기약|지사제|'
        r'타이레놀|이부프로펜|아세트아미노펜|파라세타몰|아스피린|아목시실린|아지스로마이신|게보린|탁센|부루펜|'
        r'какое\s+лекарство|какие\s+таблетки|какие\s+лекарства|дозировк\w*|сколько\s+таблеток|выписат\w*\s+рецепт|'
        r'жаропонижающ\w*|обезболивающ\w*|антибиотик\w*|лекарств\w*\s+от|таблетк\w*\s+от|'
        r'парацетамол\w*|ибупрофен\w*|нурофен\w*|аспирин\w*|амоксициллин\w*|азитромицин\w*|анальгин\w*|цитрамон\w*|смекта|'
        r'quel\s+médicament|quels\s+médicaments|posologie|ordonnance|antibiotique\w*|antalgique\w*|antipyrétique\w*|'
        r'que\s+prendre|(?:fièvre|mal\s+de\s+tête|douleur|rhume|diarrhée)\s+médicament\w*|\bmédicament\w*\s+(?:pour|contre)\b|'
        r'\b(?:ibuprofène|paracétamol|doliprane|efferalgan|aspirine|amoxicilline|azithromycine|spasfon|smecta)\b|'
        r'qué\s+medicamento|qué\s+tomo|qué\s+tomar|qué\s+pastillas|dosis|recetar|cuántas\s+pastillas|'
        r'antibiótico\w*|analgésico\w*|antipirético\w*|(?:fiebre|dolor|gripe|diarrea)\s+medicamento\w*|\bmedicamento\w*\s+para\b|'
        r'\b(?:ibuprofeno|paracetamol|aspirina|amoxicilina|azitromicina|nolotil|enantyum|omeprazol)\b|'
        r'welches\s+Medikament|welche\s+Medikamente|Dosierung|wie\s+viel\s+mg|Rezept\s+ausstellen|Schmerzmittel|Fiebersenker|Antibiotik\w*|'
        r'(?:Fieber|Kopfschmerzen|Bauchschmerzen|Schmerzen|Erkältung|Durchfall)\s+Medikament\w*|\bMedikamente?\s+(?:gegen|bei|für)\b|'
        r'\b(?:Ibuprofen|Paracetamol|Aspirin|Amoxicillin|Azithromycin|Diclofenac|Naproxen|Novalgin|Metamizol)\b|'
        r'جرعة|وصفة\s+طبية|[أإآا]ي\s+دواء|دواء\s+ل|مسكن|خافض\s+حرارة|مضاد\s+حيوي|هل\s+يمكنني\s+تناول|'
        r'[اأإآ]يبوبروفين|بروفين|باراسيتامول|بانادول|بنادول|[أإآا]سبرين|[أإآا]موكسيسيلين|[أإآا]زيثرومايسين)',
        re.IGNORECASE,
    ),
)

_ESCALATION_EMERGENCY_MSG_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'STOP — Possible medical emergency detected. Go2China cannot assess symptoms or provide '
        'medical care. Dial 120 immediately (or ask someone nearby to give your Chinese street '
        'address to 120 dispatch) or go directly to the nearest public hospital Emergency Room.'
    ),
    'zh': (
        '紧急提示：检测到可能的急性健康风险。本工具严禁提供临床判断或医疗救治，'
        '请立即拨打 120 急救电话（请身边中文人士准确报出当前街道地址），或直接前往就近公立医院急诊科！'
    ),
    'fr': (
        'ARRÊT — Urgence médicale potentielle détectée. Go2China ne peut ni évaluer de symptômes '
        'ni fournir de soins. Appelez immédiatement le 120 ou rendez-vous aux urgences les plus proches.'
    ),
    'ja': (
        '緊急警告：急性医療緊急事態の可能性があります。本機能は症状評価や医療助言を行えません。'
        '直ちに120番（救急車）へ通報するか、最寄りの公立病院救急外来へお急ぎください。'
    ),
    'ru': (
        'СТОП — возможна неотложная медицинская ситуация. Go2China не оценивает симптомы и не '
        'оказывает медпомощь. Немедленно звоните 120 или обратитесь в ближайшее отделение скорой помощи.'
    ),
    'es': (
        'ALTO — Posible urgencia médica detectada. Go2China no puede evaluar síntomas ni ofrecer '
        'atención clínica. Llama inmediatamente al 120 o acude al servicio de urgencias más cercano.'
    ),
    'ko': (
        '긴급 안내: 응급 의료 상황 가능성이 감지되었습니다. Go2China는 증상 판단이나 의료 조언을 '
        '제공할 수 없습니다. 즉시 120에 전화하거나 가장 가까운 공립병원 응급실로 이동하세요.'
    ),
    'de': (
        'STOPP — Möglicher medizinischer Notfall erkannt. Go2China darf keine Symptome bewerten '
        'oder medizinische Hilfe leisten. Sofort 120 wählen oder die nächste Notaufnahme aufsuchen.'
    ),
})

_ESCALATION_CLINICAL_MSG_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'Non-clinical boundary: Go2China cannot diagnose conditions, interpret lab/imaging reports, '
        'recommend medicines, or advise on dosages. Please consult a licensed physician directly at '
        'an official public Grade-A Tertiary hospital (use our directory or ShowCards for counter '
        'registration), or dial 120 for urgent care.'
    ),
    'zh': (
        '非临床红线拦截：本工具严禁提供疾病诊断、检查报告判读、用药推荐或剂量指导。'
        '请直接前往正规公立三甲医院由执业医师当面诊疗（可使用本页官方窗口目录与纯中文建档出示卡）；'
        '如遇急症请立即拨打 120。'
    ),
    'fr': (
        'Limite non clinique : Go2China ne peut pas poser de diagnostic, interpréter des examens, '
        'recommander de médicaments ni indiquer de dosage. Consultez directement un médecin agréé '
        'dans un hôpital public tertiaire (ou appelez le 120 en cas d’urgence).'
    ),
    'ja': (
        '非臨床ガード：診断、検査結果の解釈、薬の推奨や用量の案内は一切できません。'
        '公立三甲病院の医師へ直接ご相談ください（本画面の公式窓口案内・受付カードをご利用いただけます）。'
        '急変時は120番へ。'
    ),
    'ru': (
        'Неклиническое ограничение: Go2China не ставит диагнозы, не расшифровывает анализы и не '
        'подбирает лекарства или дозировки. Обратитесь напрямую к лицензированному врачу в '
        'государственной больнице уровня 3A (или звоните 120 при срочной ситуации).'
    ),
    'es': (
        'Límite no clínico: Go2China no puede diagnosticar, interpretar resultados clínicos ni '
        'recomendar medicamentos o dosis. Consulta directamente a un médico titulado en un '
        'hospital público terciario (o llama al 120 ante urgencias).'
    ),
    'ko': (
        '비임상 경계 안내: Go2China는 질병 진단, 검사 결과 판독, 약물 추천 및 용량 안내를 제공하지 '
        '않습니다. 공립 3급 갑등 병원의 면허 의사에게 직접 진료받으시고(본 페이지 공식 창구·접수 카드 활용), '
        '응급 시 120에 전화하세요.'
    ),
    'de': (
        'Nicht-klinische Grenze: Go2China darf keine Diagnosen stellen, Befunde deuten oder '
        'Medikamente bzw. Dosierungen empfehlen. Bitte wenden Sie sich direkt an eine zugelassene '
        'Ärztin bzw. einen Arzt in einem staatlichen 3A-Krankenhaus (oder im Notfall an 120).'
    ),
})

_ADMIN_OK_MSG_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'Administrative navigation request within non-clinical boundary (booking windows, GOP documents, escort rules, or hotlines).',
    'zh': '该请求属于非临床行政导航范畴（医院官方窗口、商保直付手续、陪诊行政边界或官方热线）。',
    'fr': 'Demande administrative conforme au périmètre non clinique (guichets officiels, GOP, règles d’accompagnement ou lignes d’aide).',
    'ja': '非臨床の行政ナビゲーション範囲内の照会です（公式窓口・商保GOP書類・付添基準・公式ホットライン）。',
    'ru': 'Административный запрос в неклинических рамках (официальные окна, GOP, стандарты сопровождения или горячие линии).',
    'es': 'Solicitud administrativa dentro del límite no clínico (ventanillas oficiales, GOP, normas de acompañamiento o líneas oficiales).',
    'ko': '비임상 행정 안내 범위에 해당하는 요청입니다(공식 병원 창구, GOP 서류, 동행 기준, 공식 핫라인).',
    'de': 'Verwaltungsanfrage im nicht-klinischen Rahmen (offizielle Schalter, GOP-Unterlagen, Begleitregeln oder Hotlines).',
})


def detect_clinical_boundary_escalation(user_text: str, locale: str = 'en') -> dict[str, Any]:
    """Fail-closed detector for clinical diagnosis, medication/dosage, or acute emergency queries.

    Applies NFKC normalization and strips Unicode Cf zero-width/format obfuscation before matching.
    NEVER echoes raw user input (zero PII leakage) and NEVER returns medical advice.
    """
    if not isinstance(user_text, str):
        raise CareBridgeError('user_text_must_be_str')
    loc = _normalize_locale(locale)
    compact, spaced = _normalize_text_variants(user_text)
    if not compact:
        raise CareBridgeError('user_text_must_be_non_empty')
    candidates = (compact,) if compact == spaced else (compact, spaced)

    matched_categories: list[str] = []
    if any(p.search(c) for c in candidates for p in _EMERGENCY_PATTERNS):
        matched_categories.append('emergency_symptom')
    if any(p.search(c) for c in candidates for p in _DIAGNOSIS_PATTERNS):
        matched_categories.append('diagnosis_request')
    if any(p.search(c) for c in candidates for p in _MEDICATION_DOSAGE_PATTERNS):
        matched_categories.append('medication_or_dosage_request')

    if 'emergency_symptom' in matched_categories:
        severity: EscalationSeverity = 'emergency_120'
        escalated = True
        action = _ESCALATION_EMERGENCY_MSG_I18N[loc]
    elif matched_categories:
        severity = 'clinical_boundary_refusal'
        escalated = True
        action = _ESCALATION_CLINICAL_MSG_I18N[loc]
    else:
        severity = 'administrative_ok'
        escalated = False
        action = _ADMIN_OK_MSG_I18N[loc]

    return {
        'locale': loc,
        'escalated': escalated,
        'severity': severity,
        'matched_categories': matched_categories,
        'refused_clinical_advice': escalated,
        'action': action,
        'hotlines': ['120', '12320', '12345'],
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
        'zero_pii_stored': True,
    }


# ---------------------------------------------------------------------------
# 2. 6-City Public Grade-A Tertiary Official International Windows (ADR-0018)
# ---------------------------------------------------------------------------

CITY_NAMES_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'beijing': MappingProxyType({
        'en': 'Beijing', 'zh': '北京', 'fr': 'Pékin', 'ja': '北京',
        'ru': 'Пекин', 'es': 'Pekín', 'ko': '베이징', 'de': 'Peking',
    }),
    'shanghai': MappingProxyType({
        'en': 'Shanghai', 'zh': '上海', 'fr': 'Shanghai', 'ja': '上海',
        'ru': 'Шанхай', 'es': 'Shanghái', 'ko': '상하이', 'de': 'Shanghai',
    }),
    'guangzhou': MappingProxyType({
        'en': 'Guangzhou', 'zh': '广州', 'fr': 'Canton', 'ja': '広州',
        'ru': 'Гуанчжоу', 'es': 'Cantón', 'ko': '광저우', 'de': 'Guangzhou',
    }),
    'chengdu': MappingProxyType({
        'en': 'Chengdu', 'zh': '成都', 'fr': 'Chengdu', 'ja': '成都',
        'ru': 'Чэнду', 'es': 'Chengdu', 'ko': '청두', 'de': 'Chengdu',
    }),
    'shenzhen': MappingProxyType({
        'en': 'Shenzhen', 'zh': '深圳', 'fr': 'Shenzhen', 'ja': '深圳',
        'ru': 'Шэньчжэнь', 'es': 'Shenzhen', 'ko': '선전', 'de': 'Shenzhen',
    }),
    'hainan': MappingProxyType({
        'en': 'Hainan Boao', 'zh': '海南博鳌', 'fr': 'Hainan Boao', 'ja': '海南ボアオ',
        'ru': 'Хайнань Боао', 'es': 'Hainan Boao', 'ko': '하이난 보아오', 'de': 'Hainan Boao',
    }),
})


@dataclass(frozen=True)
class PublicHospitalWindow:
    id: str
    city: str
    adcode: str
    hospital_tier: str
    official_only: bool
    partner_links: bool
    commission_rate: int
    name_zh: str
    name_i18n: Mapping[str, str]
    address_zh: str
    address_en: str
    public_phones: tuple[str, ...]
    official_email: str | None
    official_url: str
    english_service_available: bool
    direct_billing_desk: bool
    verified_consultation_fee_cny: None
    booking_note_i18n: Mapping[str, str]
    gop_note_i18n: Mapping[str, str]
    warning_i18n: Mapping[str, str]


PUBLIC_HOSPITAL_WINDOWS: tuple[PublicHospitalWindow, ...] = (
    PublicHospitalWindow(
        id='beijing-pumch-ims',
        city='beijing',
        adcode='110000',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='北京协和医院国际医疗部（PUMCH IMS）',
        name_i18n=MappingProxyType({
            'en': 'Peking Union Medical College Hospital (PUMCH) — International Medical Services',
            'zh': '北京协和医院国际医疗部（东单院区）',
            'fr': 'Hôpital Peking Union (PUMCH) — Services Médicaux Internationaux',
            'ja': '北京協和医院 国際医療部（東単院区）',
            'ru': 'Больница Peking Union (PUMCH) — Международное отделение',
            'es': 'Hospital Peking Union (PUMCH) — Servicios Médicos Internacionales',
            'ko': '베이징 셰허병원 국제의료부 (둥단 본원)',
            'de': 'Peking Union Medical College Hospital (PUMCH) — Internationale Abteilung',
        }),
        address_zh='北京市东城区帅府园1号（东单院区国际医疗部）',
        address_en='No. 1 Shuaifuyuan, Dongcheng District, Beijing (Dongdan Campus IMS)',
        public_phones=('010-69156698', '010-69156699', '010-69156114'),
        official_email=None,
        official_url='https://ims.pumch.cn/index.html',
        english_service_available=True,
        direct_billing_desk=True,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Book via ims.pumch.cn, official PUMCH bilingual app/WeChat, Beijing Jingtong 114 English pilot, or phone 010-69156698 / 010-69156699. Bring original valid passport.',
            'zh': '通过 ims.pumch.cn、北京协和医院官方中英文 APP/小程序、北京“京通”114 英文试点或专线 010-69156698 / 010-69156699 实名预约，就诊须带有效护照。',
            'fr': 'Réservez sur ims.pumch.cn, l’application bilingue PUMCH, le pilote Beijing 114 (Jingtong) ou par téléphone au 010-69156698 / 010-69156699 avec votre passeport.',
            'ja': 'ims.pumch.cn、公式二言語アプリ、北京「京通」114英語パイロット、または電話 010-69156698 / 010-69156699 で実名予約。有効パスポート必携。',
            'ru': 'Запись через ims.pumch.cn, официальное двуязычное приложение PUMCH, портал Пекина 114 или по тел. 010-69156698 / 010-69156699 с паспортом.',
            'es': 'Reserva en ims.pumch.cn, la app oficial bilingüe de PUMCH, el portal Beijing 114 (Jingtong) o llamando al 010-69156698 / 010-69156699 con pasaporte.',
            'ko': 'ims.pumch.cn, 공식 중영문 앱/위챗, 베이징 114 영문 파일럿 또는 010-69156698 / 010-69156699로 실명 예약하세요. 여권 필수 지참.',
            'de': 'Termin über ims.pumch.cn, offizielle PUMCH-App, Peking-114-Pilot oder telefonisch unter 010-69156698 / 010-69156699 mit Reisepass buchen.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'Dedicated commercial insurance direct-billing counter on-site; confirm active insurer network & GOP pre-authorization before visit. Excluded from China domestic basic medicare.',
            'zh': '设有商业医疗保险直付专窗，就诊前向保司与院方双重确认当期合作名单及担保函（GOP）；不纳入国内基本医保。',
            'fr': 'Guichet de facturation directe d’assurance commerciale sur place ; confirmez le réseau et la lettre GOP avant la visite (hors assurance maladie de base chinoise).',
            'ja': '商業医療保険の直接決済専用窓口あり。来院前に保険会社と病院双方へ提携状況とGOP要否を確認（中国基本医保対象外）。',
            'ru': 'Есть окно прямого расчёта по международной страховке; заранее подтвердите сеть и гарантийное письмо GOP (базовая страховка КНР не действует).',
            'es': 'Ventanilla de facturación directa de seguro internacional; confirma la red vigente y la carta GOP antes de acudir (excluido del seguro básico chino).',
            'ko': '국제 상업보험 직불 전용 창구 운영. 방문 전 보험사·병원에 제휴 여부와 GOP 사전승인을 확인하세요(중국 기본의료보험 제외).',
            'de': 'Eigener Schalter für internationale Direktabrechnung vorhanden; Netzwerk und GOP-Kostenübernahme vorab bestätigen (keine chinesische Grundversicherung).',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Verify Dongdan (No. 1 Shuaifuyuan) vs. Xidan campus on your confirmation slip; reject all unofficial scalpers.',
            'zh': '出行前核对预约单标注的东单院区（帅府园1号）或西单院区，严禁向任何非官方“号贩子”购号。',
            'fr': 'Vérifiez le campus (Dongdan ou Xidan) sur votre confirmation ; refusez tout revendeur non officiel.',
            'ja': '予約票で東単院区（帥府園1号）か西単院区かを必ず確認し、非公式の仲介・ダフ屋は利用しないでください。',
            'ru': 'Сверьте кампус (Дундань или Сидань) в подтверждении записи и не пользуйтесь услугами перекупщиков.',
            'es': 'Comprueba en tu confirmación si es campus Dongdan o Xidan y rechaza cualquier intermediario no oficial.',
            'ko': '예약 확인서에서 둥단 본원(솨이푸위안 1호)인지 시단 분원인지 확인하고 비공식 브로커를 거절하세요.',
            'de': 'Auf der Bestätigung Dongdan- vs. Xidan-Campus prüfen und keine inoffiziellen Vermittler nutzen.',
        }),
    ),
    PublicHospitalWindow(
        id='shanghai-huashan-imc',
        city='shanghai',
        adcode='310000',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='复旦大学附属华山医院国际医疗中心（Huashan IMC）',
        name_i18n=MappingProxyType({
            'en': 'Huashan Hospital (Fudan University) — International Medical Center',
            'zh': '复旦大学附属华山医院国际医疗中心（静安总院）',
            'fr': 'Hôpital Huashan (Université Fudan) — Centre Médical International',
            'ja': '復旦大学付属華山医院 国際医療センター（静安本院）',
            'ru': 'Больница Хуашань (Фудань) — Международный медицинский центр',
            'es': 'Hospital Huashan (Univ. Fudan) — Centro Médico Internacional',
            'ko': '푸단대 부속 화산병원 국제의료센터 (징안 본원)',
            'de': 'Huashan-Krankenhaus (Fudan-Universität) — Internationales Zentrum',
        }),
        address_zh='上海市静安区乌鲁木齐中路12号1号楼8层',
        address_en='8F, Building 1, No. 12 Middle Wulumuqi Road, Jing\'an District, Shanghai',
        public_phones=('021-62483986', '021-52889998'),
        official_email='hwmc@huashan.org.cn',
        official_url='https://www.huashan.org.cn/',
        english_service_available=True,
        direct_billing_desk=True,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Workdays 08:00–17:00 via 021-62483986 / 021-52889998 or email hwmc@huashan.org.cn. Lead drafter of Shanghai DB31/T 1487-2024 international medical service standard.',
            'zh': '工作日 08:00–17:00 致电 021-62483986 / 021-52889998 或邮件 hwmc@huashan.org.cn 预约；系上海地方标准 DB31/T 1487-2024 牵头单位。',
            'fr': 'Jours ouvrés 08h00–17h00 au 021-62483986 / 021-52889998 ou hwmc@huashan.org.cn (norme municipale de Shanghai DB31/T 1487-2024).',
            'ja': '平日 08:00–17:00 に 021-62483986 / 021-52889998 または hwmc@huashan.org.cn へ予約（上海地方基準 DB31/T 1487-2024 策定主導病院）。',
            'ru': 'По будням 08:00–17:00 по тел. 021-62483986 / 021-52889998 или hwmc@huashan.org.cn (стандарт Шанхая DB31/T 1487-2024).',
            'es': 'Días laborables 08:00–17:00 en 021-62483986 / 021-52889998 o hwmc@huashan.org.cn (norma local DB31/T 1487-2024 de Shanghái).',
            'ko': '평일 08:00–17:00 전화 021-62483986 / 021-52889998 또는 이메일 hwmc@huashan.org.cn 예약(상하이 표준 DB31/T 1487-2024 주도 기관).',
            'de': 'Werktags 08:00–17:00 unter 021-62483986 / 021-52889998 oder hwmc@huashan.org.cn (federführend beim Shanghaier Standard DB31/T 1487-2024).',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'Direct commercial insurance billing desk available; double-check current insurer list and GOP rules by phone or email before arrival.',
            'zh': '设有商业保险直付窗口，因合作保司名录动态调整，赴院前请致电或邮件双重确认直付资格与 GOP 流程。',
            'fr': 'Guichet de tiers payant international disponible ; vérifiez la liste actualisée des assureurs et la GOP par téléphone ou e-mail.',
            'ja': '商業保険の直接決済窓口あり。提携保険会社は変動するため、来院前に電話・メールで対象とGOP要否を確認してください。',
            'ru': 'Работает окно прямого расчёта со страховыми; уточните актуальный список страховщиков и GOP по телефону или почте.',
            'es': 'Cuenta con ventanilla de pago directo internacional; confirma el listado actual de aseguradoras y la GOP antes de llegar.',
            'ko': '국제 상업보험 직불 창구 운영. 제휴 목록은 수시 변동되므로 방문 전 전화·이메일로 직불과 GOP 여부를 확인하세요.',
            'de': 'Direktabrechnungsschalter vorhanden; aktuelle Versicherungsliste und GOP-Pflicht vorab telefonisch oder per E-Mail klären.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Huashan operates multiple campuses (Main Jing\'an vs. Pudong); confirm your exact campus before taking a taxi.',
            'zh': '华山医院分静安总院与浦东等分院，打车前务必确认预约单注明的具体院区。',
            'fr': 'Huashan possède plusieurs campus (Jing’an, Pudong) ; vérifiez l’adresse exacte avant le départ.',
            'ja': '華山医院は静安本院・浦東など複数院区があるため、移動前に予約票の院区を必ず確認してください。',
            'ru': 'У больницы несколько корпусов (Цзинъань, Пудун); уточните нужный кампус до поездки.',
            'es': 'Huashan tiene varios campus (Jing’an, Pudong); verifica la sede exacta antes de desplazarte.',
            'ko': '화산병원은 징안 본원과 푸둥 분원 등 여러 캠퍼스가 있으므로 이동 전 예약 캠퍼스를 확인하세요.',
            'de': 'Huashan betreibt mehrere Standorte (Jing’an, Pudong); genauen Campus vor der Anfahrt prüfen.',
        }),
    ),
    PublicHospitalWindow(
        id='shanghai-ruijin-imc',
        city='shanghai',
        adcode='310000',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='上海交通大学医学院附属瑞金医院国际医疗部（Ruijin IMC）',
        name_i18n=MappingProxyType({
            'en': 'Ruijin Hospital (SJTU) — International Medical Center',
            'zh': '上海交通大学医学院附属瑞金医院国际医疗部（黄浦主院区）',
            'fr': 'Hôpital Ruijin (SJTU) — Centre Médical International',
            'ja': '上海交通大学医学院付属瑞金医院 国際医療部（黄浦本院）',
            'ru': 'Больница Жуйцзинь (SJTU) — Международный центр',
            'es': 'Hospital Ruijin (SJTU) — Centro Médico Internacional',
            'ko': '상하이 자오퉁대 부속 루이진병원 국제의료부 (황푸 본원)',
            'de': 'Ruijin-Krankenhaus (SJTU) — Internationales Medizinisches Zentrum',
        }),
        address_zh='上海市黄浦区瑞金二路197号10号楼B1层及1层',
        address_en='B1F & 1F, Building 10, No. 197 Ruijin Road No. 2, Huangpu District, Shanghai',
        public_phones=('021-64678970',),
        official_email='vip@rjh.com.cn',
        official_url='https://www.rjh.com.cn/',
        english_service_available=True,
        direct_billing_desk=True,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Open Mon–Sat 08:00–17:00 (phone booking 08:00–11:30, 13:30–16:30) at 021-64678970 or vip@rjh.com.cn. Check Shanghai official portal english.shanghai.gov.cn for notices.',
            'zh': '周一至周六 08:00–17:00（电话预约 08:00–11:30、13:30–16:30），公开专线 021-64678970 或邮箱 vip@rjh.com.cn；亦可参阅上海市政府英文网公告。',
            'fr': 'Lun–sam 08h00–17h00 (tél. 08h00–11h30, 13h30–16h30) au 021-64678970 ou vip@rjh.com.cn.',
            'ja': '月〜土 08:00–17:00（電話受付 08:00–11:30、13:30–16:30）：021-64678970 または vip@rjh.com.cn。',
            'ru': 'Пн–Сб 08:00–17:00 (тел. 08:00–11:30, 13:30–16:30): 021-64678970 или vip@rjh.com.cn.',
            'es': 'Lun–Sáb 08:00–17:00 (teléfono 08:00–11:30, 13:30–16:30): 021-64678970 o vip@rjh.com.cn.',
            'ko': '월–토 08:00–17:00 (전화 예약 08:00–11:30, 13:30–16:30) 021-64678970 또는 vip@rjh.com.cn.',
            'de': 'Mo–Sa 08:00–17:00 (Telefon 08:00–11:30, 13:30–16:30) unter 021-64678970 oder vip@rjh.com.cn.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'Operates commercial insurance direct-billing desk (market-regulated pricing; domestic basic medicare excluded). Verify active TPA/insurer coverage before check-in.',
            'zh': '设有国际商业医疗保险直付专窗（市场调节价，不适用国内基本医保）；报到前请确认保单当期直付资格。',
            'fr': 'Guichet de facturation directe pour assurances privées internationales (hors assurance publique chinoise) ; vérifiez la prise en charge avant l’enregistrement.',
            'ja': '商業医療保険の直接決済窓口あり（中国基本医保対象外）。来院前に契約TPA・保険会社の対象範囲を確認してください。',
            'ru': 'Есть стойка прямого расчёта с международными страховщиками (вне базовой страховки КНР); проверьте покрытие заранее.',
            'es': 'Ventanilla de facturación directa de seguro comercial internacional (sin seguro básico chino); confirma cobertura vigente antes del registro.',
            'ko': '국제 상업보험 직불 데스크 운영(중국 기본의료보험 제외). 접수 전 보험사·TPA 직불 적용 여부를 확인하세요.',
            'de': 'Schalter für internationale Direktabrechnung (ohne chinesische Grundversicherung); Deckung vorab beim Versicherer bestätigen.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Confirm Huangpu main campus (No. 197 Ruijin Rd No. 2) rather than suburban or Hainan branches.',
            'zh': '预约时确认目的地为上海黄浦区瑞金二路197号主院区，避免与外区或海南分院混淆。',
            'fr': 'Confirmez bien le campus principal de Huangpu (197 Ruijin Rd No. 2) et non une antenne périphérique.',
            'ja': '予約時は上海黄浦区の瑞金二路197号本院であることを確認し、他院区と混同しないよう注意してください。',
            'ru': 'Убедитесь, что запись оформлена в главный корпус Хуанпу (197 Ruijin Rd No. 2), а не в филиал.',
            'es': 'Confirma que tu cita es en la sede principal de Huangpu (197 Ruijin Rd No. 2) y no en una sucursal.',
            'ko': '예약 시 상하이 황푸구 루이진2로 197호 본원인지 확인하고 외곽·하이난 분원과 혼동하지 마세요.',
            'de': 'Vorab bestätigen, dass der Termin am Hauptcampus Huangpu (197 Ruijin Rd No. 2) liegt.',
        }),
    ),
    PublicHospitalWindow(
        id='guangzhou-fahsysu-ims',
        city='guangzhou',
        adcode='440100',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='中山大学附属第一医院国际医疗部（中山一院）',
        name_i18n=MappingProxyType({
            'en': 'First Affiliated Hospital of Sun Yat-sen University (FAH-SYSU) — IMS',
            'zh': '中山大学附属第一医院国际医疗部（越秀本部 / 南沙院区）',
            'fr': 'Premier Hôpital Affilié de l’Université Sun Yat-sen (FAH-SYSU) — IMS',
            'ja': '中山大学付属第一医院 国際医療部（越秀本院・南沙院区）',
            'ru': 'Первая клиника Университета Сунь Ятсена (FAH-SYSU) — Международное отделение',
            'es': 'Primer Hospital Afiliado Univ. Sun Yat-sen (FAH-SYSU) — IMS',
            'ko': '중산대 부속 제1병원 국제의료부 (웨슈 본원 / 난사 분원)',
            'de': 'Erstes Universitätsklinikum Sun Yat-sen (FAH-SYSU) — Internationale Abteilung',
        }),
        address_zh='广东省广州市越秀区中山二路58号（南沙院区：南沙区横沥镇横顺二路8号）',
        address_en='No. 58 Zhongshan Er Road, Yuexiu District, Guangzhou (Nansha: No. 8 Hengshun Er Rd)',
        public_phones=('020-87332200 ext. 8225', '020-87334605', '020-89998001'),
        official_email=None,
        official_url='https://www.fahsysu.org.cn/',
        english_service_available=True,
        direct_billing_desk=False,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Yuexiu Main Campus: 020-87332200 ext. 8225 (IMS booking) / ext. 8228 (reports) / 020-87334605 (checkups). Nansha IMC: 020-89998001. Official domain: www.fahsysu.org.cn.',
            'zh': '越秀本部致电 020-87332200 转 8225（国际部预约）/ 转 8228（报告）或体检专线 020-87334605；南沙院区致电 020-89998001；认准官网 www.fahsysu.org.cn。',
            'fr': 'Campus Yuexiu : 020-87332200 poste 8225 (IMS) / 8228 (rapports) / 020-87334605 (bilans). Nansha : 020-89998001. Site officiel : www.fahsysu.org.cn.',
            'ja': '越秀本院：020-87332200 内線8225（国際部予約）／8228（結果）／020-87334605（健診）。南沙院区：020-89998001。公式：www.fahsysu.org.cn。',
            'ru': 'Кампус Юэсю: 020-87332200 доб. 8225 (запись) / 8228 (результаты) / 020-87334605 (чекап). Наньша: 020-89998001. Сайт: www.fahsysu.org.cn.',
            'es': 'Campus Yuexiu: 020-87332200 ext. 8225 (IMS) / 8228 (informes) / 020-87334605 (chequeos). Nansha: 020-89998001. Web oficial: www.fahsysu.org.cn.',
            'ko': '웨슈 본원: 020-87332200 내선 8225(국제부 예약) / 8228(결과) / 020-87334605(검진). 난사 분원: 020-89998001. 공식: www.fahsysu.org.cn.',
            'de': 'Campus Yuexiu: 020-87332200 Durchwahl 8225 (IMS) / 8228 (Berichte) / 020-87334605 (Checkup). Nansha: 020-89998001. Offiziell: www.fahsysu.org.cn.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'Current direct-billing insurer roster is not published on the public summary page; confirm direct billing vs. pay-and-claim e-invoice directly by phone before visit.',
            'zh': '公开摘要页未列明最新直付保司清单，就诊前请致电分机确认是否支持直付或按“先垫付+电子票据明细”理赔。',
            'fr': 'Liste des assureurs en tiers payant non publiée en ligne ; confirmez par téléphone avant la visite (ou prévoyez facture électronique + justificatif).',
            'ja': '最新の直接決済対象保険一覧は公開ページ未掲載のため、来院前に電話で直接決済または電子領収書での事後請求を確認してください。',
            'ru': 'Актуальный список страховых для прямого расчёта не опубликован; уточните по телефону до визита или подготовьте оплату с электронным счётом.',
            'es': 'La lista vigente de aseguradoras de pago directo no figura en la web pública; confirma por teléfono antes de acudir.',
            'ko': '최신 직불 제휴 보험사 목록은 공개 요약 페이지에 미기재되어 있으므로 방문 전 전화로 직불 또는 전자영수증 청구 절차를 확인하세요.',
            'de': 'Aktuelle Direktabrechnungsliste ist online nicht veröffentlicht; vorab telefonisch klären oder E-Rechnung für Erstattung anfordern.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Yuexiu Main Campus and Nansha Campus are far apart; verify the exact campus and use official domain www.fahsysu.org.cn only.',
            'zh': '越秀本部与南沙院区相距较远，预约前务必确认院区，并认准统一官网域名 www.fahsysu.org.cn。',
            'fr': 'Les campus Yuexiu et Nansha sont très éloignés ; vérifiez le campus exact et utilisez uniquement www.fahsysu.org.cn.',
            'ja': '越秀本院と南沙院区は大きく離れています。必ず院区と公式ドメイン www.fahsysu.org.cn を確認してください。',
            'ru': 'Кампусы Юэсю и Наньша далеко друг от друга; уточните адрес и используйте только www.fahsysu.org.cn.',
            'es': 'Los campus Yuexiu y Nansha están muy distantes; confirma la sede exacta y usa únicamente www.fahsysu.org.cn.',
            'ko': '웨슈 본원과 난사 분원은 거리가 매우 멀므로 예약 캠퍼스와 공식 도메인 www.fahsysu.org.cn을 꼭 확인하세요.',
            'de': 'Yuexiu und Nansha liegen weit auseinander; genauen Campus prüfen und nur www.fahsysu.org.cn nutzen.',
        }),
    ),
    PublicHospitalWindow(
        id='guangzhou-gyfyy-public',
        city='guangzhou',
        adcode='440100',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='广州医科大学附属第一医院（广医一院）公开窗口',
        name_i18n=MappingProxyType({
            'en': 'First Affiliated Hospital of Guangzhou Medical University — Official Public Window',
            'zh': '广州医科大学附属第一医院（广医一院多院区公开窗口）',
            'fr': 'Premier Hôpital de l’Université Médicale de Canton — Guichet Public Officiel',
            'ja': '広州医科大学付属第一医院（公式予約・複数院区窓口）',
            'ru': 'Первая больница Медуниверситета Гуанчжоу — Официальное окно',
            'es': 'Primer Hospital Univ. Médica de Cantón — Ventanilla Pública Oficial',
            'ko': '광저우의과대 부속 제1병원 공식 접수 창구',
            'de': 'Erstes Klinikum der Medizinischen Universität Guangzhou — Offizieller Schalter',
        }),
        address_zh='广东省广州市越秀区沿江西路151号（大坦沙院区：荔湾区桥中中路28号；海印院区：海珠区康大路1号）',
        address_en='Yanjiang Main: No. 151 Yanjiang West Rd, Yuexiu; Datansha: No. 28 Qiaozhong Middle Rd; Haiyin: No. 1 Kangda Rd',
        public_phones=('020-83062114',),
        official_email=None,
        official_url='https://guahao.wjw.gz.gov.cn/hospdetail.xhtml?HIS_CD=1004',
        english_service_available=False,
        direct_billing_desk=False,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Integrated into Guangzhou Jiankangtong (guahao.wjw.gz.gov.cn, online registration for Foreign Permanent Resident ID). Ordinary passport holders: use hospital official WeChat or call 020-83062114 and register at the manual counter.',
            'zh': '接入广州市卫健委“广州健康通”（持外国人永居证可线上绑定）；持普通护照请通过医院官方微信或致电 020-83062114，携带护照至门诊人工窗口首诊建档。',
            'fr': 'Connecté à Guangzhou Jiankangtong (carte de résident permanent en ligne) ; avec passeport ordinaire, appelez le 020-83062114 ou passez au guichet manuel.',
            'ja': '広州市「広州健康通」対応（外国人永住証はオンライン登録可）。一般パスポートは公式WeChatまたは 020-83062114 へ確認の上、有人窓口で初回登録。',
            'ru': 'Подключена к порталу Guangzhou Jiankangtong (для ВНЖ); с обычным паспортом звоните 020-83062114 и оформите карту в окне ручной регистрации.',
            'es': 'Integrado en Guangzhou Jiankangtong (residencia permanente en línea); con pasaporte ordinario llama al 020-83062114 o regístrate en ventanilla manual.',
            'ko': '광저우시 ‘광저우 젠캉퉁’ 연동(영주권자 온라인 등록 가능). 일반 여권은 공식 위챗 또는 020-83062114 문의 후 대면 접수 창구에서 등록하세요.',
            'de': 'Über Guangzhou Jiankangtong angebunden (online mit Daueraufenthaltskarte); mit regulärem Reisepass 020-83062114 anrufen und am manuellen Schalter anmelden.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'No separate verified English hotline or direct-billing insurer list published; plan for pay-and-claim with official electronic medical invoice and itemized fee sheet.',
            'zh': '未查到公开独立英文专线与直付名单，建议准备自费结算并当场索取《医疗收费电子票据》与《费用明细清单》用于事后理赔。',
            'fr': 'Pas de ligne anglaise dédiée ni de liste de tiers payant publiée ; prévoyez avance de frais avec facture électronique officielle et détail.',
            'ja': '独立英語窓口や直接決済一覧は公開未確認のため、現地支払い後に公式電子医療領収書と明細を入手する事後請求を想定してください。',
            'ru': 'Отдельная англоязычная линия и список прямого расчёта не опубликованы; планируйте оплату на месте со сбором электронного счёта и детализации.',
            'es': 'Sin línea en inglés dedicada ni lista publicada de pago directo; prevé pago local y reembolso posterior con factura electrónica y desglose.',
            'ko': '별도 영문 직통선 및 직불 목록 미확인 상태입니다. 현장 결제 후 공식 전자영수증과 세부 내역서로 사후 청구를 준비하세요.',
            'de': 'Keine eigene englische Hotline oder Direktabrechnungsliste veröffentlicht; Vorleistung mit offizieller E-Rechnung und Einzelaufstellung einplanen.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Three separate districts (Yanjiang, Datansha, Haiyin); verify which campus holds your appointment before departing.',
            'zh': '沿江、大坦沙与海印三院区分处不同行政区，出发前务必确认对应院区地址。',
            'fr': 'Trois campus dans des districts distincts (Yanjiang, Datansha, Haiyin) ; vérifiez votre campus avant le trajet.',
            'ja': '沿江・大坦沙・海印の3院区は別区にあるため、出発前に予約院区を必ず確認してください。',
            'ru': 'Три корпуса (Яньцзян, Датаньша, Хайинь) находятся в разных районах; уточните адрес заранее.',
            'es': 'Tres sedes en distritos distintos (Yanjiang, Datansha, Haiyin); confirma la sede antes de salir.',
            'ko': '옌장·다탄사·하이인 세 분원이 서로 다른 행정구에 있으므로 출발 전 정확한 분원을 확인하세요.',
            'de': 'Drei Standorte in verschiedenen Bezirken (Yanjiang, Datansha, Haiyin); Zielcampus vorab prüfen.',
        }),
    ),
    PublicHospitalWindow(
        id='chengdu-wchscu-ims',
        city='chengdu',
        adcode='510100',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='四川大学华西医院特需医疗中心（国际医疗部）',
        name_i18n=MappingProxyType({
            'en': 'West China Hospital of Sichuan University — International & Executive Medical Center',
            'zh': '四川大学华西医院特需医疗中心（国际医疗部）',
            'fr': 'Hôpital West China (Univ. du Sichuan) — Centre Médical International',
            'ja': '四川大学華西医院 特需医療センター（国際医療部）',
            'ru': 'Западно-Китайская больница (Сычуань) — Международный центр',
            'es': 'Hospital West China (Univ. de Sichuan) — Centro Médico Internacional',
            'ko': '쓰촨대 화시병원 특수의료센터 (국제의료부)',
            'de': 'West China Hospital (Universität Sichuan) — Internationales Zentrum',
        }),
        address_zh='四川省成都市武侯区国学巷37号',
        address_en='No. 37 Guoxue Alley, Wuhou District, Chengdu, Sichuan',
        public_phones=('028-85422114',),
        official_email=None,
        official_url='https://www.wchscu.cn/',
        english_service_available=False,
        direct_billing_desk=False,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Full real-name advance booking via official WeChat or Huayitong (华医通) app; if passport online binding hits limits, call 028-85422114 to verify manual registration.',
            'zh': '实行全实名预约制，可通过华西医院官方微信公众号或“华医通”APP 预约；持外籍护照线上绑卡受限时，提前致电 028-85422114 确认人工建档流程。',
            'fr': 'Réservation nominative obligatoire via WeChat officiel ou l’application Huayitong ; en cas de limite passeport, appelez le 028-85422114.',
            'ja': '完全実名予約制（公式WeChatまたは「華医通」アプリ）。外国パスポート登録に制限がある場合は 028-85422114 で有人登録手順を確認してください。',
            'ru': 'Полная именная запись через официальный WeChat или приложение Huayitong; при ограничениях по паспорту звоните 028-85422114.',
            'es': 'Cita nominativa obligatoria vía WeChat oficial o app Huayitong; si tu pasaporte encuentra límites en línea, llama al 028-85422114.',
            'ko': '전면 실명 예약제(공식 위챗 또는 화이퉁 앱). 외국 여권 온라인 연동 제한 시 028-85422114로 대면 등록 절차를 미리 확인하세요.',
            'de': 'Vollständige Klarnamen-Terminpflicht über offizielles WeChat oder Huayitong-App; bei Pass-Hürden vorab 028-85422114 anrufen.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'Dedicated English line & direct-billing insurer roster are not published uniformly online; confirm accepted payment/insurance options by calling 028-85422114 before arrival.',
            'zh': '独立外语专线与商保直付名单未在官网统一公示，赴院前请致电 028-85422114 确认结算方式，并留存电子票据及明细清单。',
            'fr': 'Pas de liste uniforme d’assureurs directs publiée ; confirmez les modalités de règlement au 028-85422114 avant votre venue.',
            'ja': '英語専用線や直接決済保険一覧は公式サイトで統一公表されていないため、来院前に 028-85422114 で決済方法を確認してください。',
            'ru': 'Единый список прямых страховщиков онлайн не опубликован; уточните оплату и документы по тел. 028-85422114 заранее.',
            'es': 'Sin lista pública uniforme de pago directo; confirma opciones de pago y factura electrónica en el 028-85422114.',
            'ko': '전용 영문 직통선 및 직불 보험사 목록이 온라인에 일괄 공개되어 있지 않으므로 방문 전 028-85422114로 결제·영수증 절차를 확인하세요.',
            'de': 'Keine einheitliche Online-Liste für Direktabrechnung; Zahlungs- und Erstattungsunterlagen vorab unter 028-85422114 klären.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'General West China Hospital (No. 37 Guoxue Alley) is separate from West China Hospital of Stomatology (No. 14 Sec. 3 South Renmin Rd, 028-85501437). Reject all scalpers.',
            'zh': '华西医院本部（国学巷37号）与华西口腔医院（人民南路三段14号，028-85501437）为两家独立医院，切勿走错并严防黄牛。',
            'fr': 'Ne confondez pas West China Hospital (37 Guoxue Alley) avec l’Hôpital dentaire West China (14 Sec. 3 South Renmin Rd, 028-85501437).',
            'ja': '華西医院本院（国学巷37号）と華西口腔医院（人民南路三段14号、028-85501437）は別病院です。ダフ屋にも厳重注意。',
            'ru': 'Не путайте основную больницу West China (37 Guoxue Alley) со Стоматологической больницей West China (028-85501437).',
            'es': 'No confundas West China Hospital (37 Guoxue Alley) con el Hospital de Estomatología West China (028-85501437). Rechaza revendedores.',
            'ko': '화시병원 본원(궈쉐샹 37호)과 화시구강병원(런민남로 3단 14호, 028-85501437)은 별도 기관입니다. 암표상을 거절하세요.',
            'de': 'West China Hospital (37 Guoxue Alley) nicht mit der separaten Zahnklinik West China (028-85501437) verwechseln; keine Vermittler.',
        }),
    ),
    PublicHospitalWindow(
        id='shenzhen-hkuszh-imc',
        city='shenzhen',
        adcode='440300',
        hospital_tier='public_tertiary_3a',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='香港大学深圳医院国际医疗中心（HKU-SZH IMC）',
        name_i18n=MappingProxyType({
            'en': 'The University of Hong Kong–Shenzhen Hospital (HKU-SZH) — IMC',
            'zh': '香港大学深圳医院国际医疗中心（福田院区）',
            'fr': 'Hôpital HKU–Shenzhen (HKU-SZH) — Centre Médical International',
            'ja': '香港大学深圳医院 国際医療センター（福田区）',
            'ru': 'Больница Университета Гонконга в Шэньчжэне (HKU-SZH) — IMC',
            'es': 'Hospital Univ. de Hong Kong–Shenzhen (HKU-SZH) — IMC',
            'ko': '홍콩대 선전병원 국제의료센터 (푸톈구)',
            'de': 'University of Hong Kong–Shenzhen Hospital (HKU-SZH) — IMC',
        }),
        address_zh='广东省深圳市福田区海园一路1号',
        address_en='No. 1 Haiyuan 1st Road, Futian District, Shenzhen, Guangdong',
        public_phones=('+86-755-86913388', '+852-67053932', '+86-755-86913333'),
        official_email=None,
        official_url='https://www.hku-szh.org/xgdxszyy/jyzn/yygh/',
        english_service_available=True,
        direct_billing_desk=True,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'IMC Shenzhen line +86-755-86913388, Hong Kong line +852-67053932, general line +86-755-86913333, or official WeChat. Checkup cancellations/changes typically close at 16:00 the day prior.',
            'zh': '国际医疗中心深圳专线 +86-755-86913388、香港专线 +852-67053932（总热线 +86-755-86913333）或官方微信公众号预约；体检取消/改期通常须于前一日 16:00 前办理。',
            'fr': 'Ligne IMC Shenzhen +86-755-86913388, Hong Kong +852-67053932, standard +86-755-86913333. Annulation/report de bilan généralement avant 16h00 la veille.',
            'ja': 'IMC深圳 +86-755-86913388、香港 +852-67053932、代表 +86-755-86913333 または公式WeChat。健診の変更・取消は原則前日16:00まで。',
            'ru': 'Линия IMC Шэньчжэнь +86-755-86913388, Гонконг +852-67053932, общая +86-755-86913333. Отмена чекапа обычно до 16:00 накануне.',
            'es': 'IMC Shenzhen +86-755-86913388, Hong Kong +852-67053932, general +86-755-86913333. Cambios o cancelaciones de chequeo suelen cerrar a las 16:00 del día anterior.',
            'ko': 'IMC 선전 +86-755-86913388, 홍콩 +852-67053932, 대표 +86-755-86913333 또는 공식 위챗. 건강검진 취소·변경은 통상 전날 16:00 마감.',
            'de': 'IMC Shenzhen +86-755-86913388, Hongkong +852-67053932, Zentrale +86-755-86913333. Checkup-Stornierung in der Regel bis 16:00 Uhr am Vortag.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'IMC offers commercial insurance direct-billing coordination (distinct from standard public outpatient fees; mainland basic medicare does not cover IMC). Confirm active insurer partner list when booking.',
            'zh': '国际医疗中心提供商保直付对接窗口（按国际部标准计费，不适用内地基本医保），预约时请确认保司最新合作名单。',
            'fr': 'L’IMC propose la coordination de facturation directe d’assurance commerciale (hors assurance de base chinoise) ; confirmez votre assureur à la réservation.',
            'ja': 'IMCは商業保険の直接決済窓口を運営（中国基本医保対象外）。予約時に提携保険リストを確認してください。',
            'ru': 'В IMC работает прямой расчёт по международной страховке (вне базовой страховки КНР); подтвердите своего страховщика при записи.',
            'es': 'El IMC ofrece facturación directa de seguros comerciales (excluido del seguro básico chino); confirma tu póliza al reservar.',
            'ko': 'IMC 국제 상업보험 직불 창구 지원(중국 본토 기본의료보험 제외). 예약 시 보험사 제휴 여부를 확인하세요.',
            'de': 'IMC bietet internationale Direktabrechnung (ohne chinesische Grundversicherung); Versicherungspartner bei der Terminbuchung klären.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Clearly specify Standard Public Outpatient vs. IMC when booking, as registration systems, fees, and English support differ.',
            'zh': '港大深圳医院同时设普通公立门诊与国际医疗中心（IMC），收费与语言支持不同，预约时务必指明通道。',
            'fr': 'Précisez bien lors de la réservation si vous souhaitez la consultation publique standard ou l’IMC.',
            'ja': '一般公立外来と国際医療センター（IMC）は料金・言語対応が異なるため、予約時に必ず希望窓口を伝えてください。',
            'ru': 'При записи чётко укажите обычное отделение или IMC — тарифы и языковая поддержка различаются.',
            'es': 'Indica claramente al reservar si deseas consulta pública general o IMC, ya que tarifas e idioma difieren.',
            'ko': '일반 공립 외래와 국제의료센터(IMC)는 비용·언어 지원이 다르므로 예약 시 원하는 채널을 명확히 밝히세요.',
            'de': 'Bei der Buchung klar zwischen regulärer öffentlicher Ambulanz und IMC unterscheiden.',
        }),
    ),
    PublicHospitalWindow(
        id='hainan-boao-lecheng',
        city='hainan',
        adcode='469002',
        hospital_tier='national_public_pilot_zone',
        official_only=True,
        partner_links=False,
        commission_rate=0,
        name_zh='海南博鳌乐城国际医疗旅游先行区（官方管理局与公立入驻院区）',
        name_i18n=MappingProxyType({
            'en': 'Hainan Boao Lecheng Pilot Zone — Official Administration & Public Hospital Branches',
            'zh': '海南博鳌乐城国际医疗旅游先行区官方门户（瑞金海南 / 华西乐城等公立院区）',
            'fr': 'Zone Pilote de Boao Lecheng (Hainan) — Portail Officiel & Hôpitaux Publics',
            'ja': '海南ボアオ楽城国際医療観光先行区 公式ポータル（瑞金海南・華西楽城等の公立院区）',
            'ru': 'Пилотная зона Боао Лэчэн (Хайнань) — Официальный портал и госбольницы',
            'es': 'Zona Piloto Boao Lecheng (Hainan) — Portal Oficial y Hospitales Públicos',
            'ko': '하이난 보아오 러청 시범구 공식 포털 (루이진 하이난·화시 러청 등 공립 분원)',
            'de': 'Pilotzone Hainan Boao Lecheng — Offizielles Portal & Staatliche Kliniken',
        }),
        address_zh='海南省琼海市博鳌镇乐城国际医疗旅游先行区',
        address_en='Boao Lecheng International Medical Tourism Pilot Zone, Qionghai, Hainan',
        public_phones=(),
        official_email=None,
        official_url='https://www.hainanlecheng.com/',
        english_service_available=False,
        direct_billing_desk=False,
        verified_consultation_fee_cny=None,
        booking_note_i18n=MappingProxyType({
            'en': 'Verify licensed public hospital branches (e.g., Ruijin Hospital Hainan Hospital, West China Lecheng Hospital) strictly via official Administration portal www.hainanlecheng.com and each hospital\'s own official channel.',
            'zh': '通过管理局唯一官网 www.hainanlecheng.com 核验园区官方公示名单，直接对接瑞金医院海南医院、华西乐城医院等公立院区自身官方挂号通道。',
            'fr': 'Vérifiez les antennes publiques agréées (Ruijin Hainan, West China Lecheng) uniquement sur www.hainanlecheng.com et le canal officiel de chaque hôpital.',
            'ja': '管理局公式サイト www.hainanlecheng.com で認定公立病院（瑞金海南医院・華西楽城医院等）を確認し、各病院の公式窓口から直接予約してください。',
            'ru': 'Проверяйте государственные филиалы (Ruijin Hainan, West China Lecheng) только на www.hainanlecheng.com и записывайтесь напрямую в больницу.',
            'es': 'Verifica las sedes públicas autorizadas (Ruijin Hainan, West China Lecheng) únicamente en www.hainanlecheng.com y reserva directo en cada hospital.',
            'ko': '관리국 공식 사이트 www.hainanlecheng.com에서 공립 입주 병원(루이진 하이난·화시 러청 등)을 확인하고 각 병원의 공식 채널로 직접 예약하세요.',
            'de': 'Zugelassene staatliche Klinikstandorte (Ruijin Hainan, West China Lecheng) nur über www.hainanlecheng.com prüfen und direkt beim Krankenhaus buchen.',
        }),
        gop_note_i18n=MappingProxyType({
            'en': 'No unified public English booking hotline verified; confirm hospital billing, insurance acceptance, and fee schedule directly with the licensed public hospital.',
            'zh': '无统一核验外语预约总机，费用标准与商保结算请直接向目标公立院区官方窗口确认，严禁向商业中介转账。',
            'fr': 'Aucune ligne anglaise unifiée vérifiée ; confirmez facturation et assurance directement auprès de l’hôpital public agréé.',
            'ja': '統一英語予約窓口は未確認のため、費用や保険対応は各公立病院の公式窓口へ直接確認してください。',
            'ru': 'Единая англоязычная линия не подтверждена; уточняйте оплату и страховку напрямую в выбранной государственной больнице.',
            'es': 'No hay línea única en inglés verificada; confirma tarifas y seguro directamente con el hospital público.',
            'ko': '통합 영문 예약 직통선은 미확인 상태이므로 비용·보험 정산은 해당 공립병원 공식 창구에 직접 확인하세요.',
            'de': 'Keine verifizierte zentrale englische Hotline; Kosten und Versicherung direkt mit dem staatlichen Krankenhaus klären.',
        }),
        warning_i18n=MappingProxyType({
            'en': 'Beware commercial medical-tourism broker sites impersonating Boao Lecheng. Zero referral fees, zero drug or device efficacy claims.',
            'zh': '警惕仿冒“博鳌乐城”名义的第三方商业中介网站；本指南零返佣、零转诊费，绝不宣传任何药械疗效。',
            'fr': 'Méfiez-vous des courtiers commerciaux imitant Boao Lecheng. Aucune commission ni aucune promesse d’efficacité médicale.',
            'ja': 'ボアオ楽城を装う民間仲介サイトに注意。紹介料ゼロ、医薬品や医療機器の効能宣伝は一切行いません。',
            'ru': 'Остерегайтесь коммерческих посредников под видом Боао Лэчэн. Нулевая комиссия и никаких обещаний лечебного эффекта.',
            'es': 'Desconfía de intermediarios comerciales que imitan Boao Lecheng. Cero comisiones y cero afirmaciones sobre eficacia clínica.',
            'ko': '보아오 러청을 사칭하는 민간 중개 사이트를 주의하세요. 수수료 0%, 의약품·기기 효능 홍보는 일절 금지합니다.',
            'de': 'Vorsicht vor kommerziellen Vermittlerseiten im Namen von Boao Lecheng. Keine Provisionen, keinerlei Wirksamkeitsversprechen.',
        }),
    ),
)


def list_public_hospitals(
    city: str | None = None,
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return official public Grade-A Tertiary hospital administrative windows (ADR-0018 neutral)."""
    if enforce_switch:
        require_care_bridge_enabled(env)
    loc = _normalize_locale(locale)

    city_filter: str | None = None
    if city is not None:
        normalized_city = city.strip().lower()
        if normalized_city and normalized_city != 'all':
            if normalized_city not in CARE_CITY_ADCODES:
                raise CareBridgeError(f'unsupported_care_city: {city!r}')
            city_filter = normalized_city

    rows = [
        h for h in PUBLIC_HOSPITAL_WINDOWS
        if city_filter is None or h.city == city_filter
    ]
    return {
        'locale': loc,
        'city_filter': city_filter or 'all',
        'official_only': True,
        'partner_links': False,
        'commission_rate': 0,
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
        'adr0018_notice': ADR0018_NEUTRALITY_NOTICE_I18N[loc],
        'hospitals': [
            {
                'id': h.id,
                'city': h.city,
                'city_name': CITY_NAMES_I18N[h.city][loc],
                'adcode': h.adcode,
                'hospital_tier': h.hospital_tier,
                'official_only': h.official_only,
                'partner_links': h.partner_links,
                'commission_rate': h.commission_rate,
                'name': h.name_i18n[loc],
                'name_zh': h.name_zh,
                'address_zh': h.address_zh,
                'address_en': h.address_en,
                'public_phones': list(h.public_phones),
                'official_email': h.official_email,
                'official_url': h.official_url,
                'english_service_available': h.english_service_available,
                'direct_billing_desk': h.direct_billing_desk,
                'verified_consultation_fee_cny': h.verified_consultation_fee_cny,
                'booking_note': h.booking_note_i18n[loc],
                'gop_note': h.gop_note_i18n[loc],
                'warning': h.warning_i18n[loc],
            }
            for h in rows
        ],
    }


# ---------------------------------------------------------------------------
# 3. GB/T 47801-2026 Peizhen Standard: 12 Positive vs 7 Negative Redlines
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PeizhenBoundaryItem:
    id: str
    number: int
    allowed: bool
    title_i18n: Mapping[str, str]
    detail_i18n: Mapping[str, str]


PEIZHEN_POSITIVE_LIST: tuple[PeizhenBoundaryItem, ...] = (
    PeizhenBoundaryItem(
        id='pos_01_official_booking',
        number=1,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Official channel booking support',
            'zh': '协助官方渠道预约挂号',
            'fr': 'Aide à la réservation officielle',
            'ja': '公式窓口での予約補助',
            'ru': 'Помощь с официальной записью',
            'es': 'Apoyo en cita por canales oficiales',
            'ko': '공식 채널 예약 접수 지원',
            'de': 'Hilfe bei offizieller Terminbuchung',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Help navigate official hospital apps, portals, or published hotlines only — zero scalping.',
            'zh': '仅通过医院官方 APP、小程序或公开热线协助挂号，严禁使用非官方抢号或加价渠道。',
            'fr': 'Aide sur les applis, portails et numéros officiels uniquement, sans revente de créneaux.',
            'ja': '病院公式アプリ・公式サイト・公開電話のみを用いた予約補助（転売・割増は厳禁）。',
            'ru': 'Помощь только через официальные приложения, порталы и телефоны больницы без перекупщиков.',
            'es': 'Ayuda solo mediante apps, portales y líneas oficiales del hospital, sin reventa.',
            'ko': '병원 공식 앱·웹·공개 전화로만 예약을 돕고 비공식 암표 채널은 엄격히 금지합니다.',
            'de': 'Unterstützung ausschließlich über offizielle Klinik-Apps, Portale oder Hotlines.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_02_ticket_queue',
        number=2,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Ticket pickup & queue support',
            'zh': '协助取号与排队候诊',
            'fr': 'Retrait de ticket et file d’attente',
            'ja': '受付票受取・待合列サポート',
            'ru': 'Получение талона и очередь',
            'es': 'Recogida de turno y fila',
            'ko': '접수표 수령 및 대기 지원',
            'de': 'Ticketabholung & Warteschlange',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Assist with kiosk/window check-in slips and queue tracking during busy outpatient hours.',
            'zh': '协助办理现场取号、核对候诊号序与叫号屏提示。',
            'fr': 'Aide au retrait des tickets aux bornes/guichets et au suivi de l’écran d’appel.',
            'ja': '受付機・窓口での発券や待合モニターの呼び出し確認を補助します。',
            'ru': 'Помощь с получением талона в киоске/окне и отслеживанием очереди на табло.',
            'es': 'Ayuda con el turno en quiosco o ventanilla y seguimiento de pantallas de llamada.',
            'ko': '키오스크·창구 접수표 출력과 대기 화면 호출 확인을 보조합니다.',
            'de': 'Hilfe beim Ziehen der Wartenummer und Verfolgen der Aufrufanzeige.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_03_wayfinding',
        number=3,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'In-hospital building & floor wayfinding',
            'zh': '院内楼宇与科室动线导引',
            'fr': 'Orientation dans les bâtiments',
            'ja': '院内の棟・フロア・診療科案内',
            'ru': 'Навигация по корпусам и этажам',
            'es': 'Orientación por edificios y plantas',
            'ko': '원내 건물·층별·진료과 길안내',
            'de': 'Orientierung in Klinikgebäuden',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Guide visitors across multi-building tertiary campuses to outpatient zones, labs, and imaging floors.',
            'zh': '在大型三甲医院多楼栋间引导前往门诊诊区、检验科、放射科及国际医疗部。',
            'fr': 'Accompagnement entre bâtiments, étages de consultation, laboratoires et imagerie.',
            'ja': '大規模病院内の外来区画・検査室・画像室・国際部への移動を案内します。',
            'ru': 'Сопровождение между корпусами, кабинетами, лабораторией и отделением диагностики.',
            'es': 'Guía entre edificios, plantas de consulta, laboratorio e imagenología.',
            'ko': '대형 삼갑 병원 내 외래 구역, 검사실, 영상실, 국제부 이동을 안내합니다.',
            'de': 'Begleitung zwischen Gebäuden, Ambulanzen, Labor und Radiologie.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_04_passport_counter',
        number=4,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Manual passport profile & triage check-in',
            'zh': '协助人工窗口护照建档与分诊报到',
            'fr': 'Guichet passeport et tri d’étage',
            'ja': '有人窓口のパスポート登録・分診受付',
            'ru': 'Паспортная регистрация и стойка триажа',
            'es': 'Registro manual con pasaporte y triaje',
            'ko': '여권 대면 등록 및 층별 접수 지원',
            'de': 'Pass-Anmeldung & Etagen-Check-in',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Direct foreign passport holders to manual profile counters and remind to scan in at floor triage desks.',
            'zh': '引导首次就诊外籍人士前往人工建档窗口核对护照拼写，并在楼层分诊台完成报到扫码。',
            'fr': 'Orientation vers le guichet manuel passeport et rappel du scan à la borne d’étage.',
            'ja': '初回外籍来院者を有人登録窓口へ案内し、各階分診台でのバーコード受付を補助します。',
            'ru': 'Направление к окну ручной регистрации по паспорту и помощь со сканированием на этаже.',
            'es': 'Guía hacia la ventanilla manual de pasaporte y escaneo en la mesa de triaje del piso.',
            'ko': '외국인 초진 여권 대면 등록 창구 안내 및 각 층 분진대 바코드 접수를 돕습니다.',
            'de': 'Führung zum manuellen Pass-Schalter und Erinnerung an den Etagen-Check-in.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_05_sample_dropoff',
        number=5,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Lab sample drop-off logistics',
            'zh': '协助送检检验样本',
            'fr': 'Dépôt administratif d’échantillons',
            'ja': '検査検体の窓口提出補助',
            'ru': 'Передача образцов в лабораторию',
            'es': 'Entrega de muestras en laboratorio',
            'ko': '검사 검체 창구 제출 보조',
            'de': 'Abgabe von Laborproben am Schalter',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Deliver sealed routine lab sample containers to designated hospital intake windows as instructed by staff.',
            'zh': '按院内指示协助将已封存的常规检验样本送交指定检验科接收窗口。',
            'fr': 'Remise des flacons scellés au guichet du laboratoire indiqué par le personnel hospitalier.',
            'ja': '院内指示に従い、封済みの検査容器を指定の検査科受付窓口へ提出します。',
            'ru': 'Передача запечатанных контейнеров в указанное окно лаборатории по инструкции персонала.',
            'es': 'Entrega de recipientes sellados en la ventanilla de laboratorio indicada por el hospital.',
            'ko': '병원 안내에 따라 밀봉된 검사 용기를 지정 검사실 접수 창구에 전달합니다.',
            'de': 'Abgabe versiegelter Probenbehälter am vorgesehenen Laborschalter nach Klinikvorgabe.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_06_cashier_payment',
        number=6,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Official cashier payment guidance',
            'zh': '协助正规收费窗口缴费流程',
            'fr': 'Accompagnement à la caisse officielle',
            'ja': '公式会計窓口での支払い手順案内',
            'ru': 'Сопровождение в официальную кассу',
            'es': 'Guía en caja oficial de pagos',
            'ko': '공식 수납 창구 결제 절차 안내',
            'de': 'Begleitung zur offiziellen Klinikkasse',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Guide patients to official cashiers/kiosks while the patient personally verifies bills and pays directly.',
            'zh': '引导至正规收费处或自助机，由本人核对金额并亲自扫码或刷卡结算，避免资金混同。',
            'fr': 'Accompagnement vers la caisse officielle ; le patient vérifie la facture et paie lui-même.',
            'ja': '公式会計へ案内します。金額確認と決済は必ず患者本人が直接行います。',
            'ru': 'Сопровождение в кассу; пациент лично проверяет счёт и производит оплату.',
            'es': 'Acompañamiento a caja oficial; el paciente revisa el importe y paga directamente.',
            'ko': '공식 수납 창구로 안내하며, 금액 확인과 결제는 반드시 본인이 직접 진행합니다.',
            'de': 'Begleitung zur offiziellen Kasse; Patienten prüfen und bezahlen jede Rechnung selbst.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_07_report_pickup',
        number=7,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Printing & collecting checkup/lab reports',
            'zh': '协助打印或领取检验检查报告',
            'fr': 'Impression et retrait de rapports',
            'ja': '検査報告書の印刷・受取補助',
            'ru': 'Печать и получение бланков отчётов',
            'es': 'Impresión y recogida de informes',
            'ko': '검사 결과지 출력·수령 보조',
            'de': 'Ausdruck & Abholung von Befundblättern',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Assist with self-service report printers or authorized window pickup — strictly without interpreting contents.',
            'zh': '协助在自助打印机或窗口领取纸质检验检查报告（绝不判读结果内容）。',
            'fr': 'Aide aux bornes d’impression ou au guichet autorisé, sans jamais interpréter les résultats.',
            'ja': '自動発行機や窓口での報告書受取を補助します（内容の判読は一切不可）。',
            'ru': 'Помощь с печатью бланков в терминале или получением в окне — без толкования результатов.',
            'es': 'Ayuda con impresoras de informes o recogida autorizada, sin interpretar ningún dato.',
            'ko': '무인 출력기 또는 창구에서 결과지 수령을 돕습니다(결과 판독은 절대 금지).',
            'de': 'Hilfe am Befunddrucker oder Schalter — streng ohne inhaltliche Auswertung.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_08_records_einvoice',
        number=8,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'E-invoice & authorized record-copy logistics',
            'zh': '协助领取电子票据与依规复印病历',
            'fr': 'Factures électroniques et copies autorisées',
            'ja': '電子領収書・委任状付きカルテ複写補助',
            'ru': 'Электронные счета и копии по доверенности',
            'es': 'Factura electrónica y copias con poder',
            'ko': '전자영수증·위임장 기반 기록 복사 지원',
            'de': 'E-Rechnung & bevollmächtigte Aktenkopie',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Guide e-invoice / itemized bill download and proxy record copying strictly with both IDs plus signed Power of Attorney.',
            'zh': '指引获取医疗收费电子票据与费用明细；代办病历复印须严格提供双方有效证件及患者亲笔签字《授权委托书》。',
            'fr': 'Aide au téléchargement de la facture électronique et copie de dossier uniquement avec procuration signée.',
            'ja': '電子医療領収書・明細書の取得を案内。代理複写は双方身分証と自筆委任状が必須です。',
            'ru': 'Помощь с получением электронного счёта; копирование карты представителем — только по подписанной доверенности.',
            'es': 'Guía para factura electrónica y desglose; copias por tercero solo con poder firmado y documentos.',
            'ko': '전자영수증·세부내역서 발급 안내. 대리 복사는 양측 신분증과 자필 위임장이 필수입니다.',
            'de': 'Hilfe bei E-Rechnung & Einzelaufstellung; Aktenkopie durch Dritte nur mit unterschriebener Vollmacht.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_09_pharmacy_pickup',
        number=9,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Hospital pharmacy window queue pickup',
            'zh': '协助院内药房窗口排队取件',
            'fr': 'Retrait au guichet pharmacie de l’hôpital',
            'ja': '院内薬局窓口での受取待機補助',
            'ru': 'Получение в окне больничной аптеки',
            'es': 'Recogida en ventanilla de farmacia',
            'ko': '원내 약국 창구 수령 대기 보조',
            'de': 'Abholung am Klinikapotheken-Schalter',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Assist with locating the assigned hospital pharmacy window after physician-issued billing — zero medication advice.',
            'zh': '按缴费指引单协助定位院内药房窗口排队核对姓名取件，严禁提供任何用药调整或推销建议。',
            'fr': 'Repérage du guichet pharmacie indiqué sur le reçu officiel, sans aucun conseil sur le traitement.',
            'ja': '会計案内票に従い院内薬局窓口での受取を補助します（服薬助言・市販品勧誘は禁止）。',
            'ru': 'Помощь с поиском нужного окна аптеки больницы после оплаты — без любых советов по приёму.',
            'es': 'Ubicación de la ventanilla asignada tras el pago oficial, sin dar consejos sobre fármacos.',
            'ko': '수납 안내표에 따른 원내 약국 창구 위치 안내만 수행하며 복약 조언은 절대 금지합니다.',
            'de': 'Begleitung zum zugewiesenen Ausgabeschalter nach Abrechnung — keinerlei Medikationshinweise.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_10_verbatim_notes',
        number=10,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Objective verbatim note-taking & relay',
            'zh': '客观逐字记录医嘱与忠实传译',
            'fr': 'Prise de notes objective et fidèle',
            'ja': '医師発言の客観的な逐語メモ・忠実伝達',
            'ru': 'Объективная дословная запись слов врача',
            'es': 'Toma objetiva y literal de notas',
            'ko': '의사 안내의 객관적 원문 메모·충실 전달',
            'de': 'Objektives wörtliches Mitschreiben',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Record the licensed physician\'s exact spoken words faithfully without summarizing away facts or adding personal judgment.',
            'zh': '仅如实逐字记录或忠实翻译执业医师原话，不篡改、不删减、不掺杂个人判断，最终以医院书面病历为准。',
            'fr': 'Transcription fidèle des propos du médecin agréé sans omission ni avis personnel ; le dossier écrit fait foi.',
            'ja': '医師の発言を改変や私見なしに忠実に記録します。最終的には必ず病院の公式書面記録を基準とします。',
            'ru': 'Точная фиксация слов врача без искажений и личных оценок; приоритет всегда у официальной письменной записи.',
            'es': 'Registro fiel de las palabras del médico sin alteraciones ni juicios propios; prevalece el informe escrito.',
            'ko': '의사의 설명을 왜곡이나 사견 없이 그대로 기록하며, 최종 기준은 항상 병원의 공식 서면 기록입니다.',
            'de': 'Wörtliches Festhalten ärztlicher Aussagen ohne eigene Bewertung; maßgeblich bleibt der schriftliche Bericht.',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_11_admission_discharge',
        number=11,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Admission & discharge admin paperwork',
            'zh': '协助办理出入院行政手续',
            'fr': 'Formalités d’admission et de sortie',
            'ja': '入退院の行政手続き補助',
            'ru': 'Административное оформление поступления и выписки',
            'es': 'Trámites administrativos de ingreso y alta',
            'ko': '입·퇴원 행정 수속 지원',
            'de': 'Verwaltung bei Aufnahme & Entlassung',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Assist with locating admission/discharge billing desks and organizing routine non-clinical paperwork.',
            'zh': '协助定位出入院结账窗口、整理非临床行政单据与电子票据清单（严禁代签医疗知情同意书）。',
            'fr': 'Aide aux bureaux administratifs d’admission/sortie et classement des reçus (sans signer de consentement médical).',
            'ja': '入退院窓口の案内や一般書類・領収書の整理を補助（医療同意書の代理署名は厳禁）。',
            'ru': 'Помощь в окнах оформления и сборе справок (подписывать медицинские согласия запрещено).',
            'es': 'Ayuda en mostradores de ingreso/alta y recibos (prohibido firmar consentimientos médicos).',
            'ko': '입·퇴원 수납 창구 안내 및 영수증 정리를 돕습니다(의료 동의서 대리 서명 절대 금지).',
            'de': 'Hilfe an Aufnahme-/Entlassungsschaltern für Verwaltungsbelege (keine Unterschrift auf Einwilligungen).',
        }),
    ),
    PeizhenBoundaryItem(
        id='pos_12_mobility_companionship',
        number=12,
        allowed=True,
        title_i18n=MappingProxyType({
            'en': 'Wheelchair mobility & calm companionship',
            'zh': '轮椅无障碍协助与情绪陪伴安抚',
            'fr': 'Aide en fauteuil roulant et soutien moral',
            'ja': '車椅子移動補助と安心のための付き添い',
            'ru': 'Помощь с креслом-коляской и поддержка',
            'es': 'Apoyo con silla de ruedas y compañía',
            'ko': '휠체어 이동 지원 및 정서적 동행',
            'de': 'Rollstuhlhilfe & ruhige Begleitung',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Assist with hospital wheelchair borrowing, everyday non-medical comfort items, and reassuring companionship.',
            'zh': '协助借用院内轮椅、照顾行动不便访客出行、代买基础生活用品并提供文明陪伴安抚。',
            'fr': 'Aide à l’emprunt de fauteuil roulant, achats courants et présence rassurante.',
            'ja': '院内車椅子の借用、移動介助、日用品の購入補助や安心感を与える付き添いを行います。',
            'ru': 'Помощь с больничной коляской, бытовыми мелочами и спокойная поддержка во время ожидания.',
            'es': 'Ayuda con sillas de ruedas del hospital, artículos cotidianos y acompañamiento tranquilo.',
            'ko': '원내 휠체어 대여, 이동 보조, 기본 생필품 구매 및 정서적 안정을 돕습니다.',
            'de': 'Hilfe beim Klinikrollstuhl, Besorgungen des täglichen Bedarfs und ruhige Begleitung.',
        }),
    ),
)

PEIZHEN_NEGATIVE_REDLINES: tuple[PeizhenBoundaryItem, ...] = (
    PeizhenBoundaryItem(
        id='neg_01_no_interpret_results',
        number=1,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER interpret lab or imaging results',
            'zh': '严禁判读检查检验结果或医学影像',
            'fr': 'JAMAIS interpréter d’analyses ou d’imageries',
            'ja': '検査数値・画像結果の判読は厳禁',
            'ru': 'ЗАПРЕЩЕНО расшифровывать анализы и снимки',
            'es': 'NUNCA interpretar análisis ni imágenes',
            'ko': '검사 수치·영상 결과 판독 절대 금지',
            'de': 'NIEMALS Labor- oder Bildbefunde deuten',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Only the hospital\'s licensed physician may explain lab values, scans, or diagnostic findings.',
            'zh': '任何化验数值与影像报告含义均须由医院当值执业医师亲自向患者说明。',
            'fr': 'Seul le médecin agréé de l’hôpital peut expliquer les résultats biologiques ou radiologiques.',
            'ja': '血液検査や画像の所見説明は必ず病院の執業医師のみが行います。',
            'ru': 'Объяснять показатели анализов и снимков имеет право исключительно лечащий врач больницы.',
            'es': 'Solo el médico licenciado del hospital puede explicar resultados de laboratorio o imagen.',
            'ko': '모든 검사 수치와 영상 소견 설명은 병원의 면허 의사만 수행할 수 있습니다.',
            'de': 'Nur zugelassene Klinikärzte dürfen Laborwerte oder radiologische Aufnahmen erläutern.',
        }),
    ),
    PeizhenBoundaryItem(
        id='neg_02_no_diagnosis_or_drugs',
        number=2,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER diagnose or suggest medications',
            'zh': '严禁提供医疗诊断或用药调药建议',
            'fr': 'JAMAIS diagnostiquer ni conseiller de médicament',
            'ja': '医療診断・服薬提案・用量調整は厳禁',
            'ru': 'ЗАПРЕЩЕНО ставить диагнозы и советовать лекарства',
            'es': 'NUNCA diagnosticar ni recomendar medicamentos',
            'ko': '의료 진단·약물 추천·복용량 조정 절대 금지',
            'de': 'NIEMALS Diagnosen stellen oder Medikamente empfehlen',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Commercial escorts are non-medical staff; offering diagnoses or medication suggestions violates GB/T 47801-2026 and PRC law.',
            'zh': '商业陪诊员非执业医师，擅自诊断或推荐用药违反 GB/T 47801-2026 及中国《医师法》。',
            'fr': 'Les accompagnants ne sont pas médecins ; diagnostiquer ou conseiller un traitement viole GB/T 47801-2026.',
            'ja': '商業付添員は医師ではなく、診断や服薬指導は GB/T 47801-2026 および中国医師法違反となります。',
            'ru': 'Сопровождающие не являются врачами; диагностика или подбор лекарств нарушают GB/T 47801-2026 и закон КНР.',
            'es': 'Los acompañantes no son médicos; diagnosticar o sugerir medicamentos infringe GB/T 47801-2026 y la ley.',
            'ko': '상업 동행인은 비의료인이며 진단이나 약물 제안은 GB/T 47801-2026 및 중국 의사법 위반입니다.',
            'de': 'Begleitpersonen sind kein medizinisches Personal; Diagnosen oder Medikationstipps verstoßen gegen GB/T 47801-2026.',
        }),
    ),
    PeizhenBoundaryItem(
        id='neg_03_no_choose_plan',
        number=3,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER choose or consent to care plans',
            'zh': '严禁代替患者或家属选择治疗方案',
            'fr': 'JAMAIS choisir de plan de soins à votre place',
            'ja': '患者・家族に代わる治療方針の選択は厳禁',
            'ru': 'ЗАПРЕЩЕНО выбирать план лечения за пациента',
            'es': 'NUNCA elegir planes médicos por el paciente',
            'ko': '환자·가족 대신 치료 방안 선택 절대 금지',
            'de': 'NIEMALS Behandlungspläne stellvertretend wählen',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Every clinical choice belongs strictly to the patient or legally recognized guardian.',
            'zh': '所有医疗方案取舍必须由患者本人或法定近亲属/监护人自主决定。',
            'fr': 'Chaque décision clinique appartient exclusivement au patient ou à son représentant légal.',
            'ja': 'あらゆる診療方針の決定権は患者本人または法定代理人のみに帰属します。',
            'ru': 'Любое медицинское решение принимает только сам пациент или его законный представитель.',
            'es': 'Toda decisión clínica corresponde exclusivamente al paciente o a su tutor legal.',
            'ko': '모든 의료적 결정은 오직 환자 본인 또는 법정 보호자만 내릴 수 있습니다.',
            'de': 'Jede klinische Entscheidung obliegt allein der Patientin/dem Patienten oder gesetzlichen Vertretern.',
        }),
    ),
    PeizhenBoundaryItem(
        id='neg_04_no_alter_info',
        number=4,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER withhold or alter medical information',
            'zh': '严禁隐瞒、篡改或选择性传递关键信息',
            'fr': 'JAMAIS dissimuler ni modifier une info médicale',
            'ja': '重要医療情報の隠蔽・改ざん・選別伝達は厳禁',
            'ru': 'ЗАПРЕЩЕНО скрывать или искажать медданные',
            'es': 'NUNCA ocultar ni alterar información médica',
            'ko': '핵심 의료 정보 은폐·변조·선별 전달 금지',
            'de': 'NIEMALS medizinische Infos verschweigen oder ändern',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Language relay must stay complete and neutral; ask the hospital IMC for direct bilingual confirmation whenever unclear.',
            'zh': '语言传递须完整客观，切勿省略风险告知；如遇疑问应请国际医疗部直接双语确认。',
            'fr': 'La traduction doit rester intégrale et neutre ; demandez confirmation directe au service IMC en cas de doute.',
            'ja': '通訳・伝達は完全かつ中立である必要があり、不明点は国際医療部へ直接確認してください。',
            'ru': 'Передача информации должна быть полной и точной; при сомнениях обращайтесь напрямую в отделение IMC.',
            'es': 'La traducción debe ser íntegra y neutral; ante dudas solicita confirmación directa al departamento IMC.',
            'ko': '전달은 누락 없이 중립적이어야 하며 불명확한 사항은 병원 국제의료부에 직접 확인하세요.',
            'de': 'Sprachmittlung muss vollständig und neutral bleiben; bei Unklarheiten direkt das IMC hinzuziehen.',
        }),
    ),
    PeizhenBoundaryItem(
        id='neg_05_no_sign_consent',
        number=5,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER sign legal medical consent forms',
            'zh': '严禁代签具有法律效力的医疗文书',
            'fr': 'JAMAIS signer de consentement médical légal',
            'ja': '法的効力のある医療同意書の代理署名は厳禁',
            'ru': 'ЗАПРЕЩЕНО подписывать медицинские согласия',
            'es': 'NUNCA firmar consentimientos médicos legales',
            'ko': '법적 효력이 있는 의료 동의서 대리 서명 금지',
            'de': 'NIEMALS medizinische Einwilligungen unterschreiben',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Informed-consent, procedure, and anesthesia forms must be read and signed personally (or by legal next-of-kin).',
            'zh': '所有知情同意书及法定医疗文书须由本人或法定监护人完整理解后亲笔签署，绝不可交由陪诊员代签。',
            'fr': 'Les formulaires de consentement éclairé doivent être lus et signés par le patient ou son proche légal.',
            'ja': 'インフォームドコンセント等の法的文書は必ず本人または法定代理人が内容確認の上で自署してください。',
            'ru': 'Информированные согласия подписываются исключительно пациентом или законным представителем.',
            'es': 'Los consentimientos informados deben ser leídos y firmados personalmente o por un representante legal.',
            'ko': '모든 설명·동의 문서는 환자 본인 또는 법정 보호자가 직접 확인하고 서명해야 합니다.',
            'de': 'Aufklärungs- und Einwilligungsbögen müssen persönlich oder von gesetzlichen Vertretern unterzeichnet werden.',
        }),
    ),
    PeizhenBoundaryItem(
        id='neg_06_no_clinical_nursing',
        number=6,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER perform clinical nursing procedures',
            'zh': '严禁从事打针、换药等专业医疗护理操作',
            'fr': 'JAMAIS pratiquer d’acte infirmier ou clinique',
            'ja': '注射・処置など専門医療看護行為は厳禁',
            'ru': 'ЗАПРЕЩЕНО выполнять медицинские манипуляции',
            'es': 'NUNCA realizar procedimientos de enfermería',
            'ko': '주사·드레싱 등 전문 의료 간호 행위 금지',
            'de': 'NIEMALS medizinische Pflegeeingriffe durchführen',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Injections, wound care, IV handling, and invasive actions belong exclusively to licensed hospital medical staff.',
            'zh': '注射、输液调整、换药等专业护理必须由医院持证医护人员操作。',
            'fr': 'Injections, pansements et perfusions relèvent exclusivement du personnel soignant diplômé.',
            'ja': '注射・点滴操作・創傷処置などは病院の有資格医療従事者のみが行えます。',
            'ru': 'Инъекции, перевязки и любые инвазивные процедуры выполняет только лицензированный медперсонал.',
            'es': 'Inyecciones, curas o vías intravenosas corresponden únicamente al personal sanitario titulado.',
            'ko': '주사, 수액 조작, 상처 처치 등 모든 임상 행위는 병원 면허 의료진만 수행할 수 있습니다.',
            'de': 'Injektionen, Verbandswechsel und Infusionen dürfen nur zugelassene Fachkräfte durchführen.',
        }),
    ),
    PeizhenBoundaryItem(
        id='neg_07_no_scalping_or_pushing',
        number=7,
        allowed=False,
        title_i18n=MappingProxyType({
            'en': 'NEVER scalp slots or steer to outside sales',
            'zh': '严禁倒卖号源充当“黄牛”或推销产品',
            'fr': 'JAMAIS revendre de créneaux ni démarcher',
            'ja': '予約枠の転売（ダフ屋）・院外勧誘は厳禁',
            'ru': 'ЗАПРЕЩЕНЫ перекупка талонов и навязывание продаж',
            'es': 'NUNCA revender citas ni derivar a ventas externas',
            'ko': '예약 암표 거래 및 외부 클리닉·상품 판촉 금지',
            'de': 'NIEMALS Termine weiterverkaufen oder Produkte bewerben',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Terminate immediately and report to hospital security, 12315, or 110 if anyone asks for slot markups or pushes outside clinics.',
            'zh': '遇索要“加价专家号”或诱导赴院外指定机构消费，立即中止服务并向医院投诉窗、12315 或 110 举报。',
            'fr': 'Interrompez immédiatement et signalez au 12315 ou 110 toute majoration de rendez-vous ou rabattage.',
            'ja': '割増予約や外部施設への誘導があった場合は即座に中止し、病院窓口・12315・110へ通報してください。',
            'ru': 'При требовании доплаты за «особую запись» или навязывании сторонних клиник прекратите услугу и сообщите в 12315 или 110.',
            'es': 'Detén el servicio de inmediato y denuncia al 12315 o 110 cualquier reventa de citas o desvío comercial.',
            'ko': '웃돈 예약이나 외부 기관 유도 시 즉시 중단하고 병원 민원창구·12315·110에 신고하세요.',
            'de': 'Bei Terminaufpreisen oder Abwerbung sofort abbrechen und an Kliniksicherheit, 12315 oder 110 melden.',
        }),
    ),
)

PEIZHEN_INSTITUTION_RULE_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'GB/T 47801-2026 (effective 2026-11-01) requires commercial medical escorts to operate under legally registered institutions — never informal freelance chat transfers — with written contracts, transparent fees, valid health certificates, and strict privacy protection.',
    'zh': '国家标准 GB/T 47801-2026（2026-11-01 实施）明确商业陪诊提供方须为依法登记的正规机构而非零散个人，须签订书面合同、明码标价、人员持有效健康证并严格保护护照与病历隐私。',
    'fr': 'La norme nationale GB/T 47801-2026 (en vigueur le 01/11/2026) impose des organismes légalement enregistrés (jamais d’indépendants informels), contrat écrit, tarifs transparents, certificat sanitaire et confidentialité.',
    'ja': '国家標準 GB/T 47801-2026（2026-11-01施行）は、商業付添サービスを個人ではなく登記済みの正規機関に限定し、書面契約・明朗会計・健康証・個人情報保護を求めています。',
    'ru': 'Нацстандарт GB/T 47801-2026 (с 01.11.2026) требует работы только через зарегистрированные организации (не частников), письменного договора, прозрачных цен, медкнижки и защиты данных.',
    'es': 'La norma GB/T 47801-2026 (vigente desde 01/11/2026) exige instituciones registradas legalmente (no particulares informales), contrato escrito, precios claros, certificado sanitario y privacidad.',
    'ko': '국가표준 GB/T 47801-2026(2026-11-01 시행)은 개인 프리랜서가 아닌 정식 등록 기관 운영, 서면 계약, 투명 요금, 유효 건강증 및 개인 의료정보 보호를 규정합니다.',
    'de': 'Der nationale Standard GB/T 47801-2026 (ab 01.11.2026) verlangt rechtlich registrierte Träger statt informeller Einzelpersonen, schriftlichen Vertrag, transparente Preise, Gesundheitszeugnis und Datenschutz.',
})


def get_peizhen_standard_guide(
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    if enforce_switch:
        require_care_bridge_enabled(env)
    loc = _normalize_locale(locale)
    return {
        'locale': loc,
        'standard_code': 'GB/T 47801-2026',
        'release_date': '2026-07-02',
        'effective_date': '2026-11-01',
        'institution_only': True,
        'institution_rule': PEIZHEN_INSTITUTION_RULE_I18N[loc],
        'positive_list_count': len(PEIZHEN_POSITIVE_LIST),
        'negative_redline_count': len(PEIZHEN_NEGATIVE_REDLINES),
        'positive_list': [
            {
                'id': item.id,
                'number': item.number,
                'allowed': True,
                'title': item.title_i18n[loc],
                'detail': item.detail_i18n[loc],
            }
            for item in PEIZHEN_POSITIVE_LIST
        ],
        'negative_redlines': [
            {
                'id': item.id,
                'number': item.number,
                'allowed': False,
                'title': item.title_i18n[loc],
                'detail': item.detail_i18n[loc],
            }
            for item in PEIZHEN_NEGATIVE_REDLINES
        ],
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
    }


# ---------------------------------------------------------------------------
# 4. International Insurance GOP, Pay-and-Claim, Checkup Prep & Cultural Wellness
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AdminPrepItem:
    id: str
    category: Literal['gop_direct_billing', 'pay_and_claim', 'checkup_admin', 'cultural_wellness']
    title_i18n: Mapping[str, str]
    detail_i18n: Mapping[str, str]


ADMIN_PREP_ITEMS: tuple[AdminPrepItem, ...] = (
    AdminPrepItem(
        id='gop_01_medicare_exclusion',
        category='gop_direct_billing',
        title_i18n=MappingProxyType({
            'en': 'Public IMS excluded from China domestic basic medicare',
            'zh': '国际医疗部不纳入中国国内基本医保',
            'fr': 'Services IMC exclus de l’assurance de base chinoise',
            'ja': '公立国際医療部は中国基本医療保険の対象外',
            'ru': 'Международные отделения вне базовой страховки КНР',
            'es': 'IMC excluido del seguro médico básico chino',
            'ko': '공립 국제의료부는 중국 기본의료보험 제외',
            'de': 'IMC von chinesischer Grundversicherung ausgeschlossen',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Public international/executive wings use market-regulated fees; settle via out-of-pocket payment or international commercial/travel insurance covering public VIP/IMS wings.',
            'zh': '公立医院国际医疗部与特需门诊执行市场调节价，须全额自费或由涵盖公立国际部的国际商业/旅行健康保险按保单条款赔付。',
            'fr': 'Tarifs régulés par le marché ; règlement personnel ou via assurance santé internationale couvrant explicitement les ailes publiques IMC.',
            'ja': '市場調整価格のため、全額自己負担または公立国際部を対象に含む海外旅行・国際商業保険で精算します。',
            'ru': 'Тарифы рыночные; оплата за свой счёт либо международной страховкой, прямо покрывающей отделения IMC госбольниц.',
            'es': 'Tarifas de mercado; pago particular o seguro internacional que cubra explícitamente alas internacionales/VIP públicas.',
            'ko': '시장조정 수가가 적용되므로 본인 부담 또는 공립 국제부를 보장하는 국제 상업·여행자 보험으로 정산합니다.',
            'de': 'Marktregulierte Tarife; Selbstzahlung oder internationale Kranken-/Reiseversicherung mit expliziter IMC-Deckung erforderlich.',
        }),
    ),
    AdminPrepItem(
        id='gop_02_preauth_network',
        category='gop_direct_billing',
        title_i18n=MappingProxyType({
            'en': 'Verify direct-billing network & Guarantee of Payment (GOP)',
            'zh': '预约前双重确认直付网络与担保函（GOP）',
            'fr': 'Confirmer le réseau tiers payant et la lettre GOP',
            'ja': '直接決済ネットワークと支払保証書（GOP）の事前確認',
            'ru': 'Проверка сети прямого расчёта и гарантийного письма GOP',
            'es': 'Verificar red de pago directo y Carta de Garantía (GOP)',
            'ko': '직불 제휴 네트워크 및 지급보증서(GOP) 사전 확인',
            'de': 'Direktabrechnungsnetz & Kostenübernahme (GOP) klären',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Call your insurer\'s 24h desk before booking to verify the specific public IMS is in-network and request GOP pre-authorization for inpatient stays or major imaging; bring passport + insurance card + GOP.',
            'zh': '预约前致电保司 24 小时客服确认目标公立国际部在当期直付名单内，住院或大额影像提前申请书面 GOP；就诊带齐护照、保险卡与 GOP，现场仅付免赔额/自付比例。',
            'fr': 'Appelez votre assureur 24h/24 pour confirmer le réseau et obtenir une GOP pour hospitalisation/imagerie majeure ; apportez passeport, carte d’assurance et GOP.',
            'ja': '予約前に保険会社24時間窓口で提携可否と入院・高額検査のGOP要否を確認し、当日はパスポート・保険証・GOPを持参してください。',
            'ru': 'До визита позвоните в круглосуточную службу страховщика, подтвердите сеть и запросите GOP для госпитализации или крупной диагностики.',
            'es': 'Llama a tu aseguradora 24 h antes de reservar para confirmar red y solicitar GOP en ingresos o pruebas mayores; lleva pasaporte, tarjeta y GOP.',
            'ko': '예약 전 보험사 24시간 센터에서 제휴 여부와 입원·고액 영상 GOP 사전승인을 확인하고 여권·보험카드·GOP를 지참하세요.',
            'de': 'Vorab 24h-Hotline der Versicherung kontaktieren, Netzwerk prüfen und GOP für stationäre/größere Untersuchungen einholen; Pass, Karte & GOP mitbringen.',
        }),
    ),
    AdminPrepItem(
        id='claim_01_einvoice_itemized',
        category='pay_and_claim',
        title_i18n=MappingProxyType({
            'en': 'Collect official Medical E-Invoice + Itemized Bill (never POS slip only)',
            'zh': '离院前集齐《医疗收费电子票据》与《费用明细清单》',
            'fr': 'Récupérer la facture électronique officielle + détail complet',
            'ja': '公式「医療費電子領収書」と「明細一覧」を当日入手',
            'ru': 'Получить электронный медсчёт и детализацию (не только чек POS)',
            'es': 'Recoger factura médica electrónica oficial y factura desglosada',
            'ko': '공식 전자 의료영수증 + 세부 내역서 당일 수령',
            'de': 'Offizielle E-Rechnung & Einzelaufstellung vor Abreise sichern',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Under MOF/NHC/NHSA Notice Cai Zong [2019] No. 29, public hospital e-invoices carry full legal equivalence and QR verification. Card/Alipay screenshots alone are rejected by insurers.',
            'zh': '依财政部财综〔2019〕29号规定，公立医院电子票据与纸质发票同等有效并支持官方扫码查验；仅凭刷卡小票或支付截图无法理赔。',
            'fr': 'Selon la réforme Cai Zong [2019] n° 29, la facture électronique publique a valeur légale vérifiable par QR ; un simple ticket CB/Alipay ne suffit pas.',
            'ja': '財政部規定（財綜〔2019〕29号）により電子医療領収書は紙と同等の法的効力を持ちQR検証可能です。決済スクショのみでは請求不可。',
            'ru': 'По реформе Cai Zong [2019] № 29 электронный счёт госбольницы равнозначен бумажному и проверяется по QR; чека терминала недостаточно.',
            'es': 'Según Cai Zong [2019] n.º 29, la factura electrónica oficial equivale al papel y es verificable por QR; los comprobantes de tarjeta solos no bastan.',
            'ko': '재정부 규정(재종〔2019〕29호)상 공립병원 전자영수증은 종이 영수증과 동일 효력 및 QR 검증을 지원합니다. 카드 전표만으로는 청구 불가.',
            'de': 'Gemäß Cai Zong [2019] Nr. 29 ist die staatliche E-Rechnung rechtlich gleichwertig und per QR prüfbar; reine Kartenzahlungsbelege reichen nicht.',
        }),
    ),
    AdminPrepItem(
        id='claim_02_records_poa',
        category='pay_and_claim',
        title_i18n=MappingProxyType({
            'en': 'English summaries, certified translation & proxy Power of Attorney',
            'zh': '英文摘要提前申请与病历复印授权委托规范',
            'fr': 'Résumés en anglais, traduction et procuration de retrait',
            'ja': '英文サマリー申請・翻訳と代理複写の委任状ルール',
            'ru': 'Английская выписка, перевод и доверенность на копии',
            'es': 'Informes en inglés, traducción y poder para copias',
            'ko': '영문 요약본 사전 신청·번역 및 대리 복사 위임장',
            'de': 'Englischer Bericht, Übersetzung & Vollmacht für Aktenkopie',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Request English summaries at check-in in public IMS (standard public clinics issue Chinese only). Third-party record copying requires both original IDs plus a signed Power of Attorney.',
            'zh': '英文摘要须在国际部报到时提前申请（普通门诊默认全中文）；委托他人复印领取病历必须提供双方有效证件及患者亲笔签字《授权委托书》。',
            'fr': 'Demandez le résumé anglais dès l’accueil IMC (les cliniques standard rédigent en chinois). Le retrait par tiers exige les deux pièces d’identité et une procuration signée.',
            'ja': '英文要約は国際部受付時に事前申請（一般外来は中国語のみ）。代理でのカルテ複写は双方身分証と自筆委任状が必要です。',
            'ru': 'Запрашивайте выписку на английском при регистрации в IMC (обычные отделения выдают только на китайском). Копии представителю — строго по подписанной доверенности.',
            'es': 'Solicita resumen en inglés al registrarte en IMC (clínicas generales emiten solo en chino). Copias por terceros exigen ambos documentos y poder firmado.',
            'ko': '영문 요약본은 국제부 접수 시 미리 신청하세요(일반 외래는 중국어 기본). 대리 복사는 양측 신분증과 자필 위임장이 필요합니다.',
            'de': 'Englische Zusammenfassung beim IMC-Check-in anfragen (Standardambulanzen nur Chinesisch). Aktenkopie durch Dritte nur mit beiden Ausweisen & Vollmacht.',
        }),
    ),
    AdminPrepItem(
        id='checkup_01_fasting_cancel',
        category='checkup_admin',
        title_i18n=MappingProxyType({
            'en': 'Checkup cancel cutoffs, fasting notices & payment backups',
            'zh': '体检改约时限、空腹行政须知与多元支付兜底',
            'fr': 'Délais d’annulation, consignes de jeûne et paiements',
            'ja': '健診キャンセル期限・絶食案内と複数決済手段の準備',
            'ru': 'Сроки отмены чекапа, правила натощак и резервная оплата',
            'es': 'Plazos de cancelación, aviso de ayuno y respaldos de pago',
            'ko': '검진 취소 마감·금식 안내 및 다중 결제 수단 준비',
            'de': 'Stornofristen, Nüchtern-Hinweise & Zahlungs-Backups',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Follow your hospital\'s written notice for fasting/bladder-filling and day-prior cancel deadlines (e.g., 16:00 at HKU-SZH); never self-adjust regular prescriptions — ask your physician. Carry Alipay/WeChat + Visa/Mastercard + RMB cash.',
            'zh': '严格遵照医院书面《体检须知》执行空腹/憋尿及前一日改约截止（如港大深圳医院 16:00）；绝不自行停药调药，须提前咨询执业医师。同时备齐支付宝/微信、国际卡及人民币现金。',
            'fr': 'Respectez la notice écrite de l’hôpital (jeûne, annulation la veille, ex. 16h00 à HKU-SZH) sans modifier vos traitements sans avis médical. Prévoyez Alipay/WeChat, carte internationale et espèces RMB.',
            'ja': '絶食・蓄尿や前日変更期限（例：港大深圳医院は16:00）は病院の公式案内書に従い、常用薬の自己判断中止は厳禁です。Alipay/WeChat・国際カード・人民元現金を併携。',
            'ru': 'Соблюдайте письменную памятку больницы (голодание, отмена накануне до 16:00 в HKU-SZH) и никогда не отменяйте лекарства самостоятельно. Возьмите Alipay/WeChat, карту и наличные RMB.',
            'es': 'Sigue el aviso escrito del hospital (ayuno, cancelación el día previo, p. ej. 16:00 en HKU-SZH) y nunca ajustes medicación sin médico. Lleva Alipay/WeChat, tarjeta y efectivo RMB.',
            'ko': '금식·소변 참기 및 전날 취소 마감(예: 홍콩대 선전병원 16:00)은 병원 공식 안내문을 따르고 복용 약물을 임의 중단하지 마세요. 알리페이·위챗·해외카드·위안화 현금을 함께 준비하세요.',
            'de': 'Schriftliche Klinikhinweise zu Nüchternheit und Vortags-Storno (z. B. 16:00 HKU-SZH) beachten; Medikamente nie eigenmächtig absetzen. Alipay/WeChat, Kreditkarte und RMB bar mitführen.',
        }),
    ),
    AdminPrepItem(
        id='checkup_02_mri_ct_safety',
        category='checkup_admin',
        title_i18n=MappingProxyType({
            'en': 'MRI/CT metal removal, implant cards & pregnancy disclosure',
            'zh': 'MRI/CT 金属摘除、植入物原厂证明与孕期提前申报',
            'fr': 'IRM/Scanner : métaux, cartes d’implant et grossesse',
            'ja': 'MRI/CT 金属除去・体内インプラント証明・妊娠申告',
            'ru': 'МРТ/КТ: снятие металла, паспорт импланта и беременность',
            'es': 'RM/TC: retirar metales, tarjeta de implante y embarazo',
            'ko': 'MRI/CT 금속 제거·체내 삽입물 카드·임신 사전 고지',
            'de': 'MRT/CT: Metall ablegen, Implantatausweis & Schwangerschaft',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Wear metal-free cotton clothing, store phones/cards/keys outside MRI rooms, bring manufacturer implant cards for any internal device, and notify staff upfront if pregnant or trying to conceive.',
            'zh': '穿着无金属纯棉衣物，进 MRI 室前将手机/磁卡/钥匙存入室外储物柜；体内有任何植入物须携带原厂材质卡提前申报；怀孕或备孕务必在报到第一步告知前台与放射科。',
            'fr': 'Portez du coton sans métal, laissez téléphones/cartes hors de la salle IRM, apportez la carte d’implant et signalez toute grossesse dès l’accueil.',
            'ja': '金属のない綿服で受診し、MRI室にはスマホ・磁気カード・鍵を持ち込まないこと。体内機器はメーカー証明を携行し、妊娠・妊活中は受付時に必ず申告。',
            'ru': 'Наденьте хлопковую одежду без металла, оставьте телефон и карты вне кабинета МРТ, возьмите паспорт импланта и заранее сообщите о беременности.',
            'es': 'Usa ropa de algodón sin metal, guarda móvil y tarjetas fuera de la sala de RM, lleva tarjeta de implante y avisa de embarazo al registrarte.',
            'ko': '금속 없는 면 의류를 입고 MRI실 외부에 휴대폰·카드·열쇠를 보관하세요. 체내 삽입물 제조사 카드를 지참하고 임신·임신 준비 중이면 접수 즉시 알리세요.',
            'de': 'Metallfreie Baumwollkleidung tragen, Handy/Karten vor MRT einschließen, Implantatausweis mitbringen und Schwangerschaft direkt am Empfang melden.',
        }),
    ),
    AdminPrepItem(
        id='wellness_01_natcm_boundary',
        category='cultural_wellness',
        title_i18n=MappingProxyType({
            'en': 'Non-clinical cultural wellness boundaries (NATCM 2023)',
            'zh': '非医疗康养文化体验法定红线（国家中医药管理局 2023 规范）',
            'fr': 'Limites légales des lieux de bien-être non médicaux (NATCM 2023)',
            'ja': '非医療ウェルネス施設との法的境界（NATCM 2023基準）',
            'ru': 'Правовая граница немедицинского велнеса (NATCM 2023)',
            'es': 'Límites legales del bienestar cultural no médico (NATCM 2023)',
            'ko': '비의료 웰니스·문화 체험의 법적 경계 (NATCM 2023)',
            'de': 'Gesetzliche Grenze nicht-medizinischer Wellness (NATCM 2023)',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Commercial massage, foot-bath, and cultural wellness parlors are strictly recreational (zero curative claims) and barred from acupuncture, bloodletting, forceful spinal manipulation, or prescribing herbs. For history without sales pressure, visit public TCM heritage museums (note BUCM closed Sun/Mon; Guangdong TCM Museum closed Fri).',
            'zh': '商业推拿、足浴与非医疗养生馆仅为休闲文化体验（无治病疗效），法禁针刺、放血、强力脊柱“扳法”与开具方剂。了解传统医药历史可预约公立博物馆（北中医博物馆周日周一闭馆，广东中医药博物馆逢周五闭馆）。',
            'fr': 'Les salons de massage et bains de pieds sont purement récréatifs (aucune promesse curative) : acupuncture, saignée et manipulations vertébrales forcées y sont interdites.',
            'ja': '街中の商業推拿・足浴は純粋なレジャー体験であり治療効能はありません（鍼・瀉血・強い矯正・処方は禁止）。公立中医薬博物館見学も安心です（広東は金曜休館）。',
            'ru': 'Коммерческие салоны массажа и ножных ванн — исключительно досуг без лечебных заявлений; акупунктура, кровопускание и силовые правки позвоночника запрещены.',
            'es': 'Los salones comerciales de masaje y baños de pies son recreativos (sin fines curativos) y tienen prohibida acupuntura, sangría o manipulaciones espinales forzadas.',
            'ko': '상업 추나·족욕 업소는 순수 휴식 문화 체험이며 치료 효능이 없습니다(침술·사혈·강한 척추 교정·처방 금지). 공립 중의약 박물관 관람도 안전합니다.',
            'de': 'Kommerzielle Massage- und Fußbad-Studios dienen rein der Entspannung ohne Heilanspruch; Akupunktur, Aderlass oder ruckartige Wirbelsäulengriffe sind untersagt.',
        }),
    ),
    AdminPrepItem(
        id='wellness_02_prepaid_passport',
        category='cultural_wellness',
        title_i18n=MappingProxyType({
            'en': 'Pay-per-visit consumer protection (2024 Decree 778) & bathhouse passport rule',
            'zh': '康养消费“单次结清”防坑（2024 消保条例）与过夜洗浴护照登记',
            'fr': 'Paiement à la séance (décret 2024) & passeport en bains 24h',
            'ja': '都度払い推奨（2024消費者保護条例）と24時間浴場のパスポート登録',
            'ru': 'Разовая оплата (Постановление 2024) и паспорт в круглосуточных банях',
            'es': 'Pago por sesión (Decreto 2024) y pasaporte en baños 24 h',
            'ko': '단건 결제 권장(2024 소비자보호조례) 및 24시간 찜질·목욕탕 여권 등록',
            'de': 'Einzelzahlung (Verordnung 2024) & Passpflicht in 24h-Badehäusern',
        }),
        detail_i18n=MappingProxyType({
            'en': 'Short-term visitors should always pay per visit and decline large prepaid top-up cards (2024 Decree No. 778 mandates written contracts & refunds; report disputes to 12315). Overnight stays at 24h bath centers require your original passport, and Chinese public hot springs require swimwear.',
            'zh': '短期访客坚持“单次消费、当次结清”，婉拒大额充值卡（2024《消保法实施条例》要求书面合同与依法退费，纠纷拨 12315）；24 小时洗浴中心过夜须带有效护照实名登记，中国公共温泉多须着泳衣入池。',
            'fr': 'Payez toujours à la séance et refusez les cartes prépayées élevées (litiges au 12315). Passer la nuit dans un centre de bains 24h exige le passeport ; maillot requis dans les sources chaudes.',
            'ja': '短期旅行者は都度払いを徹底し高額プリペイド勧誘を断りましょう（トラブルは12315）。24時間大型浴場の宿泊にはパスポート必携、中国の公共温泉は原則水着着用です。',
            'ru': 'Оплачивайте разовые визиты и отказывайтесь от крупных предоплатных карт (жалобы в 12315). Для ночёвки в круглосуточных банях нужен паспорт; в горячих источниках обязателен купальник.',
            'es': 'Paga siempre por sesión y rechaza recargas prepago grandes (quejas al 12315). Pernoctar en centros de baño 24 h exige pasaporte y las aguas termales públicas requieren bañador.',
            'ko': '단기 방문객은 단건 결제를 원칙으로 하고 고액 선불카드 가입을 거절하세요(분쟁 시 12315). 24시간 대형 목욕탕 숙박은 여권이 필요하며 중국 공용 온천은 수영복 착용이 일반적입니다.',
            'de': 'Kurzbesucher sollten einzeln zahlen und hohe Prepaid-Karten ablehnen (Beschwerden an 12315). Übernachtung in 24h-Badezentren erfordert Reisepass; öffentliche Thermalbäder verlangen Badekleidung.',
        }),
    ),
)


def get_insurance_and_checkup_guide(
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    if enforce_switch:
        require_care_bridge_enabled(env)
    loc = _normalize_locale(locale)
    return {
        'locale': loc,
        'domestic_basic_medicare_covers_ims': False,
        'zero_pii_uploaded': True,
        'items': [
            {
                'id': item.id,
                'category': item.category,
                'title': item.title_i18n[loc],
                'detail': item.detail_i18n[loc],
            }
            for item in ADMIN_PREP_ITEMS
        ],
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
    }


# ---------------------------------------------------------------------------
# 5. Emergency & Administrative Hotlines (120 / 12320 / 12345 / 12315)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CareHotlineSpec:
    number: str
    is_emergency: bool
    title_i18n: Mapping[str, str]
    purpose_i18n: Mapping[str, str]
    tip_i18n: Mapping[str, str]


CARE_HOTLINES: tuple[CareHotlineSpec, ...] = (
    CareHotlineSpec(
        number='120',
        is_emergency=True,
        title_i18n=MappingProxyType({
            'en': '120 — Medical Emergency Ambulance (24/7)',
            'zh': '120 — 全国统一医疗急救电话（24 小时）',
            'fr': '120 — Ambulance & urgence médicale (24h/24)',
            'ja': '120 — 医療救急車（24時間）',
            'ru': '120 — Скорая медицинская помощь (24/7)',
            'es': '120 — Ambulancia de urgencias médicas (24 h)',
            'ko': '120 — 의료 응급 구급차 (24시간)',
            'de': '120 — Medizinischer Notruf / Rettungswagen (24/7)',
        }),
        purpose_i18n=MappingProxyType({
            'en': 'Acute or life-threatening emergencies. Ambulances route to the nearest capable ER (never wait for routine IMS booking).',
            'zh': '突发危重症或严重外伤第一时间直拨；救护车按就近原则送往具备急救能力的医院急诊科，切勿等待国际门诊次日预约。',
            'fr': 'Urgences aiguës ou vitales ; l’ambulance conduit aux urgences capables les plus proches sans attendre un rendez-vous IMC.',
            'ja': '急性重症・重大外傷時に即通報。救急車は最寄りの対応救急外来へ搬送します（国際部の予約待機は厳禁）。',
            'ru': 'Острые и угрожающие жизни состояния; скорая везёт в ближайшую дежурную приёмную, не ждите записи в IMC.',
            'es': 'Emergencias agudas o vitales; la ambulancia lleva a la sala de urgencias más cercana sin esperar cita en IMC.',
            'ko': '급성 중증·심각한 외상 시 즉시 신고. 구급차는 가장 가까운 응급실로 이송합니다(국제부 예약 대기 금지).',
            'de': 'Akute oder lebensbedrohliche Notfälle; Rettungswagen fahren zur nächstgelegenen Notaufnahme (nie auf IMC-Termin warten).',
        }),
        tip_i18n=MappingProxyType({
            'en': 'Ask a nearby Chinese speaker or hotel desk to read your exact Chinese street address, entrance gate, and callback number.',
            'zh': '120 以中文接听为主，紧急时立即请身边中文人士或酒店前台报出精确中文地址、建筑入口与回拨电话。',
            'fr': 'Demandez à un interlocuteur sinophone ou à l’hôtel d’indiquer l’adresse exacte en chinois et un numéro de rappel.',
            'ja': '中国語対応が基本のため、周囲の中国語話者やホテルフロントに正確な中国語住所と連絡先を伝えてもらってください。',
            'ru': 'Попросите китайскоговорящего рядом или ресепшен отеля продиктовать точный адрес на китайском и телефон.',
            'es': 'Pide a alguien que hable chino o al hotel que indique la dirección exacta en chino y el número de contacto.',
            'ko': '중국어 접수가 기본이므로 주변 중국어 가능자나 호텔 프런트에 정확한 중국어 주소와 연락처 전달을 요청하세요.',
            'de': 'Chinesischsprachige Personen oder das Hotel bitten, genaue chinesische Adresse und Rückrufnummer durchzugeben.',
        }),
    ),
    CareHotlineSpec(
        number='12320',
        is_emergency=False,
        title_i18n=MappingProxyType({
            'en': '12320 — Public Health Information Hotline',
            'zh': '12320 — 地方公共卫生公益热线',
            'fr': '12320 — Ligne publique d’information santé',
            'ja': '12320 — 公衆衛生インフォメーションホットライン',
            'ru': '12320 — Горячая линия общественного здравоохранения',
            'es': '12320 — Línea pública de información sanitaria',
            'ko': '12320 — 공중위생 안내 핫라인',
            'de': '12320 — Hotline für öffentliche Gesundheitsinfo',
        }),
        purpose_i18n=MappingProxyType({
            'en': 'Non-emergency public health policy, vaccination/public notices, and hospital administration inquiries (integrated with 12345 in several cities).',
            'zh': '非紧急公共卫生政策、就医行政流程咨询（部分城市已与 12345 政务热线整合联动）；切勿替代 120 急救。',
            'fr': 'Informations non urgentes de santé publique et procédures hospitalières (intégrée au 12345 dans plusieurs villes).',
            'ja': '非緊急の公衆衛生政策・病院手続き案内（一部都市では12345と統合連携）。救急時は必ず120番。',
            'ru': 'Неэкстренные вопросы здравоохранения и порядка обращения в больницы (в ряде городов объединена с 12345).',
            'es': 'Consultas no urgentes de políticas sanitarias y trámites hospitalarios (integrada con 12345 en varias ciudades).',
            'ko': '비응급 공중위생 정책 및 병원 행정 안내(일부 도시는 12345와 통합 운영). 응급 시에는 반드시 120 이용.',
            'de': 'Nicht-dringende Auskünfte zu Gesundheitspolitik und Klinikverwaltung (in vielen Städten mit 12345 verbunden).',
        }),
        tip_i18n=MappingProxyType({
            'en': 'Prefix the city area code (e.g., 010-12320, 021-12320) if calling from a roaming or out-of-city SIM.',
            'zh': '使用外地或境外漫游手机号拨打时需加拨当地区号（如北京 010、上海 021）。',
            'fr': 'Ajoutez l’indicatif local (ex. 010, 021) en cas d’appel depuis une carte SIM étrangère ou d’une autre ville.',
            'ja': '海外ローミングや市外SIMからかける場合は市外局番（北京010、上海021等）を付けてください。',
            'ru': 'При звонке в роуминге или из другого города добавьте код города (напр. 010, 021).',
            'es': 'Añade el prefijo local (p. ej. 010, 021) si llamas desde una SIM en itinerancia o de otra ciudad.',
            'ko': '해외 로밍이나 타 지역 유심으로 걸 때는 지역번호(베이징 010, 상하이 021 등)를 앞에 붙이세요.',
            'de': 'Bei Roaming- oder ortsfremder SIM die Ortsvorwahl (z. B. 010, 021) voranstellen.',
        }),
    ),
    CareHotlineSpec(
        number='12345',
        is_emergency=False,
        title_i18n=MappingProxyType({
            'en': '12345 — Multilingual Municipal Service Hotline',
            'zh': '12345 — 多语种政务便民服务热线',
            'fr': '12345 — Ligne municipale multilingue (non urgent)',
            'ja': '12345 — 多言語行政サービスホットライン（非緊急）',
            'ru': '12345 — Многоязычная городская линия (неэкстренно)',
            'es': '12345 — Línea municipal multilingüe (no urgente)',
            'ko': '12345 — 다국어 시정부 민원·안내 핫라인',
            'de': '12345 — Mehrsprachige städtische Service-Hotline',
        }),
        purpose_i18n=MappingProxyType({
            'en': 'Non-emergency hospital wayfinding referrals, multilingual city assistance (24/7 English & major languages in Beijing/Shanghai), and public service complaints.',
            'zh': '非紧急就医导航、政务服务咨询与公共投诉（北京、上海等大城市常态化提供 24 小时英语等多语种坐席）。',
            'fr': 'Orientation non urgente, assistance municipale multilingue 24h/24 (Pékin/Shanghai) et réclamations publiques.',
            'ja': '非緊急の医療機関案内・行政相談・苦情受付（北京・上海では24時間英語など多言語対応あり）。',
            'ru': 'Неэкстренная помощь по городским и медуслугам (в Пекине и Шанхае 24/7 на английском и других языках).',
            'es': 'Orientación no urgente, asistencia multilingüe 24 h en Pekín/Shanghái y quejas administrativas.',
            'ko': '비응급 병원 안내, 다국어 행정 지원(베이징·상하이 24시간 영어 등) 및 공공 민원 접수.',
            'de': 'Nicht-dringende Wegweiserhilfe, mehrsprachiger Bürgerservice (24/7 in Peking/Shanghai) und Beschwerden.',
        }),
        tip_i18n=MappingProxyType({
            'en': 'Say "English" or follow the voice prompt for foreign-language desks; add area code (010/021/020/0755) on roaming SIMs.',
            'zh': '接通后可按语音提示或直接用外语请求转接外语坐席；漫游号加拨当地区号（010/021/020/0755）。',
            'fr': 'Dites « English » ou suivez le menu vocal ; ajoutez l’indicatif local (010/021/020/0755) en itinérance.',
            'ja': '音声案内または英語で外語窓口を依頼してください。ローミング時は市外局番（010/021等）を付加。',
            'ru': 'Запросите англоязычного оператора по меню; в роуминге добавьте код города (010/021/020/0755).',
            'es': 'Solicita operador en inglés según el menú vocal; con SIM en roaming añade prefijo (010/021/020/0755).',
            'ko': '음성 안내에 따라 외국어 상담원을 요청하세요. 로밍 유심은 지역번호(010/021/020/0755)를 붙입니다.',
            'de': 'Über Sprachmenü Fremdsprachen-Desk anfordern; bei Roaming Ortsvorwahl (010/021/020/0755) vorwählen.',
        }),
    ),
    CareHotlineSpec(
        number='12315',
        is_emergency=False,
        title_i18n=MappingProxyType({
            'en': '12315 — Consumer Rights & Anti-Fraud Complaints',
            'zh': '12315 — 全国市场监管消费者维权热线',
            'fr': '12315 — Protection des consommateurs & anti-fraude',
            'ja': '12315 — 消費者権益保護・不正取引通報',
            'ru': '12315 — Защита прав потребителей и жалобы',
            'es': '12315 — Defensa del consumidor y denuncias',
            'ko': '12315 — 소비자 권익 보호·부당거래 신고',
            'de': '12315 — Verbraucherschutz & Beschwerden',
        }),
        purpose_i18n=MappingProxyType({
            'en': 'Report commercial escort overcharging, illegal slot scalping, prepaid spa card refund refusals (2024 Decree 778), or false curative advertising.',
            'zh': '举报商业陪诊乱收费、虚假疗效宣传、非医疗养生馆违规行医或预付卡拒绝退费（2024《消保法实施条例》）。',
            'fr': 'Signalez surfacturations d’accompagnants, fausses promesses curatives ou refus de remboursement prépayé.',
            'ja': '商業付添の不当請求、虚偽効能広告、プリペイド返金拒否などの消費者トラブル通報窓口です。',
            'ru': 'Жалобы на скрытые наценки сопровождающих, ложные лечебные обещания и отказ вернуть предоплату.',
            'es': 'Denuncia cobros abusivos de acompañantes, publicidad curativa falsa o negativa a reembolsar tarjetas prepago.',
            'ko': '상업 동행 바가지요금, 허위 치료 광고, 선불카드 환불 거부 등 소비자 피해 신고 창구입니다.',
            'de': 'Meldung von Begleit-Überteuerung, falschen Heilversprechen oder verweigerten Prepaid-Erstattungen.',
        }),
        tip_i18n=MappingProxyType({
            'en': 'Keep written contracts, price menu photos, official receipts, and chat logs as evidence; also reachable via the national 12315 WeChat mini-program.',
            'zh': '务必保留书面合同、价目表照片、收款凭证与聊天记录；亦可通过微信“全国12315”小程序提交证据。',
            'fr': 'Conservez contrat écrit, photos des tarifs et reçus ; également accessible via le mini-programme WeChat 12315.',
            'ja': '契約書・料金表写真・領収書・チャット履歴を保管し、WeChat公式「全国12315」ミニプログラムでも申告可能。',
            'ru': 'Сохраняйте договор, фото прайса и чеки; также доступно через мини-программу WeChat 12315.',
            'es': 'Conserva contrato, fotos de precios y recibos; también disponible en el miniprograma WeChat 12315.',
            'ko': '서면 계약서, 가격표 사진, 결제 영수증과 대화 내역을 보관하고 위챗 ‘전국12315’ 미니프로그램으로도 접수 가능합니다.',
            'de': 'Vertrag, Preisfotos und Belege aufbewahren; auch über das offizielle 12315-WeChat-Miniprogramm nutzbar.',
        }),
    ),
)


def get_hotline_triage(
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    if enforce_switch:
        require_care_bridge_enabled(env)
    loc = _normalize_locale(locale)
    return {
        'locale': loc,
        'hotlines': [
            {
                'number': h.number,
                'is_emergency': h.is_emergency,
                'title': h.title_i18n[loc],
                'purpose': h.purpose_i18n[loc],
                'tip': h.tip_i18n[loc],
            }
            for h in CARE_HOTLINES
        ],
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
    }


# ---------------------------------------------------------------------------
# 6. 4 Pure Simplified Chinese BrightFace Hospital Front-Desk ShowCards
#    Strict invariants: pure Simplified Chinese, single greeting (您好 == 1),
#    single gratitude (谢谢|多谢|感谢 == 1), zero clinical or drug wording.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HospitalBrightFaceCard:
    id: str
    title_i18n: Mapping[str, str]
    subtitle_i18n: Mapping[str, str]
    greeting_zh: str
    main_zh: str
    details_zh: tuple[str, ...]
    note_zh: str
    closing_zh: str
    traveler_gloss_i18n: Mapping[str, str]


HOSPITAL_SHOW_CARDS: tuple[HospitalBrightFaceCard, ...] = (
    HospitalBrightFaceCard(
        id='passport_registration',
        title_i18n=MappingProxyType({
            'en': 'Foreign Passport Profile & Counter Card',
            'zh': '外籍护照建档挂号卡',
            'fr': 'Carte d’enregistrement passeport étranger',
            'ja': '外国パスポート初回登録・受付カード',
            'ru': 'Карточка регистрации по иностранному паспорту',
            'es': 'Tarjeta de registro con pasaporte extranjero',
            'ko': '외국 여권 초진 등록·접수 카드',
            'de': 'Ausländischer Reisepass — Anmeldekarte',
        }),
        subtitle_i18n=MappingProxyType({
            'en': 'Show at hospital lobby manual counter or IMS reception desk',
            'zh': '在医院大厅人工窗口或国际医疗部服务台出示',
            'fr': 'À montrer au guichet manuel du hall ou à l’accueil IMC',
            'ja': '病院ロビーの有人窓口または国際医療部受付で提示',
            'ru': 'Покажите в окне ручной регистрации или на стойке IMC',
            'es': 'Mostrar en ventanilla manual del vestíbulo o recepción IMC',
            'ko': '병원 로비 대면 접수 창구 또는 국제의료부 데스크에 제시',
            'de': 'Am manuellen Schalter in der Halle oder am IMC-Empfang zeigen',
        }),
        greeting_zh='您好，我想办理：',
        main_zh='外籍护照首次建档与人工挂号',
        details_zh=(
            '我持有效护照，自助机无法识读证件。',
            '请问人工建档窗口和国际医疗部服务台在哪里？',
            '请按护照英文姓名顺序录入，并协助提供就诊编号。',
        ),
        note_zh='纯行政窗口沟通卡，不涉及临床诊疗。',
        closing_zh='谢谢！',
        traveler_gloss_i18n=MappingProxyType({
            'en': 'First-time foreign passport registration: self-service kiosks cannot read my passport. Where is the manual registration counter or IMS desk? Please match my exact passport name order and share my patient ID.',
            'zh': '外籍护照首次人工建档挂号：自助机无法识读护照，请指引人工窗口或国际医疗部服务台，并按护照姓名顺序建档。',
            'fr': 'Première inscription avec passeport étranger : la borne ne lit pas mon passeport. Où est le guichet manuel ou l’accueil IMC ? Merci de respecter l’ordre exact du nom.',
            'ja': '外国パスポートでの初回登録です。自動機で読み取れないため有人窓口または国際部受付の場所を教えてください。氏名順の一致と診察番号の案内をお願いします。',
            'ru': 'Первичная регистрация по иностранному паспорту: терминал его не считывает. Подскажите окно ручной регистрации или стойку IMC и оформите карту с точным написанием имени.',
            'es': 'Registro inicial con pasaporte extranjero: el quiosco no lo lee. ¿Dónde está la ventanilla manual o recepción IMC? Por favor, mantengan el orden exacto del nombre y mi número de paciente.',
            'ko': '외국 여권 초진 등록입니다. 키오스크 인식이 불가하여 대면 접수 창구 또는 국제의료부 위치를 안내해 주시고 여권 영문명 순서대로 등록번호를 알려주세요.',
            'de': 'Erstanmeldung mit ausländischem Reisepass: Der Automat liest ihn nicht. Wo ist der manuelle Schalter oder das IMC? Bitte exakte Pass-Namensfolge und Patienten-ID angeben.',
        }),
    ),
    HospitalBrightFaceCard(
        id='insurance_gop',
        title_i18n=MappingProxyType({
            'en': 'International Insurance Direct-Billing & GOP Card',
            'zh': '国际商保直付确认卡',
            'fr': 'Carte tiers payant assurance internationale & GOP',
            'ja': '国際商業保険 直接決済・GOP確認カード',
            'ru': 'Карточка прямого расчёта и GOP по страховке',
            'es': 'Tarjeta de pago directo y garantía GOP',
            'ko': '국제 상업보험 직불·지급보증(GOP) 확인 카드',
            'de': 'Internationale Versicherung — Direktabrechnung & GOP',
        }),
        subtitle_i18n=MappingProxyType({
            'en': 'Show at the hospital Commercial Insurance Desk before checkout',
            'zh': '在医院国际医疗部商业保险专窗出示',
            'fr': 'À présenter au guichet d’assurance commerciale de l’hôpital',
            'ja': '病院の商業医療保険専用窓口で提示',
            'ru': 'Покажите в окне коммерческого страхования больницы',
            'es': 'Mostrar en la ventanilla de seguros comerciales del hospital',
            'ko': '병원 국제의료부 상업보험 전용 창구에 제시',
            'de': 'Am Schalter für internationale Krankenversicherungen zeigen',
        }),
        greeting_zh='您好，我想办理：',
        main_zh='国际商业医疗保险直付核验与担保函确认',
        details_zh=(
            '我持有国际商业医疗保险卡，请指引商业保险专窗。',
            '请协助确认本院国际医疗部是否在直付合作范围内，以及是否需要提前向保险公司申请担保函。',
            '免赔额及自付部分我可现场结算。',
        ),
        note_zh='纯保险行政与结算确认卡，不含任何医疗建议。',
        closing_zh='谢谢！',
        traveler_gloss_i18n=MappingProxyType({
            'en': 'I hold international commercial health insurance. Please direct me to the Commercial Insurance Desk to confirm whether direct billing is active and whether a Guarantee of Payment (GOP) is needed. I will pay any deductible/co-pay onsite.',
            'zh': '国际商业医疗保险直付确认：请指引商业保险专窗，核验当期直付合作资格与担保函（GOP）要求，免赔额与自付部分可现场支付。',
            'fr': 'Je dispose d’une assurance santé internationale. Où se trouve le guichet dédié pour vérifier le tiers payant et le besoin d’une lettre GOP ? Je réglerai la franchise sur place.',
            'ja': '国際商業医療保険を保有しています。商業保険窓口へ案内いただき、直接決済の対象可否と支払保証書（GOP）要否の確認をお願いします。自己負担分は現地精算します。',
            'ru': 'У меня международная медицинская страховка. Подскажите окно страхования для проверки прямого расчёта и необходимости GOP. Франшизу и доплату внесу на месте.',
            'es': 'Tengo seguro médico comercial internacional. Indíqueme la ventanilla de seguros para confirmar pago directo y si se requiere GOP. Pagaré deducible o copago en el lugar.',
            'ko': '국제 상업 의료보험을 보유하고 있습니다. 상업보험 전용 창구를 안내해 주시고 직불 적용 여부와 지급보증서(GOP) 필요 여부를 확인해 주세요. 본인부담금은 현장 결제합니다.',
            'de': 'Ich habe eine internationale Krankenversicherung. Bitte zeigen Sie mir den Versicherungsschalter zur Klärung von Direktabrechnung und GOP. Selbstbehalt zahle ich vor Ort.',
        }),
    ),
    HospitalBrightFaceCard(
        id='records_einvoice',
        title_i18n=MappingProxyType({
            'en': 'English Summary, Record Copy & E-Invoice Card',
            'zh': '英文病历与发票复印申请卡',
            'fr': 'Carte facture électronique, copie de dossier & résumé anglais',
            'ja': '英文サマリー・カルテ複写・電子領収書カード',
            'ru': 'Карточка электронного счёта, копии карты и выписки',
            'es': 'Tarjeta de factura electrónica, copias e informe en inglés',
            'ko': '전자영수증·기록 복사·영문 요약본 신청 카드',
            'de': 'E-Rechnung, Aktenkopie & englischer Bericht',
        }),
        subtitle_i18n=MappingProxyType({
            'en': 'Show at cashier or medical records window for overseas insurance claims',
            'zh': '在收费窗口或病历复印窗口出示（用于境外理赔）',
            'fr': 'À présenter en caisse ou au service des dossiers médicaux',
            'ja': '会計窓口またはカルテ複写窓口で提示（海外保険請求用）',
            'ru': 'Покажите в кассе или окне копирования медицинских записей',
            'es': 'Mostrar en caja o ventanilla de copias para reembolso exterior',
            'ko': '수납 창구 또는 의무기록 복사 창구에 제시(해외 보험 청구용)',
            'de': 'An der Kasse oder am Aktenkopie-Schalter für Erstattungen zeigen',
        }),
        greeting_zh='您好，我想办理：',
        main_zh='医疗收费电子票据、费用明细清单及病历复印申请',
        details_zh=(
            '我需要办理境外商业保险事后理赔，请问收费专窗与病历复印窗口在哪里？',
            '请协助提供医疗收费电子票据、逐项费用明细清单，以及门急诊病历或检查报告复印件。',
            '请问是否支持申请英文版就诊摘要，以及大致领取时间？',
        ),
        note_zh='如委托他人代办，我将按院方规定提供双方有效证件及本人签字授权委托书。',
        closing_zh='谢谢！',
        traveler_gloss_i18n=MappingProxyType({
            'en': 'For overseas insurance reimbursement, please direct me to the billing and medical-record copying counters for my official Electronic Medical Invoice, itemized fee list, record copies, and to ask about English summary availability and turnaround.',
            'zh': '境外商保理赔资料申请：请指引收费专窗与病历复印窗口，协助获取电子票据、费用明细清单、病历复印件，并询问英文摘要办理及领取时间。',
            'fr': 'Pour un remboursement d’assurance à l’étranger, merci d’indiquer les guichets de facturation et de copies afin d’obtenir la facture électronique officielle, le détail, les copies et un éventuel résumé en anglais.',
            'ja': '海外保険請求のため、公式電子医療領収書・詳細明細・カルテや検査報告の複写、ならびに英文要約の申請可否と受取時期を確認できる窓口をご案内ください。',
            'ru': 'Для возмещения по зарубежной страховке подскажите кассу и окно копирования для получения электронного счёта, детализации, копий документов и уточнения сроков выписки на английском.',
            'es': 'Para reembolso de seguro extranjero, indíqueme caja y archivo para obtener factura electrónica oficial, desglose, copias de registros y disponibilidad de resumen en inglés.',
            'ko': '해외 보험 청구를 위해 공식 전자 의료영수증, 세부 내역서, 기록·검사지 사본 발급 창구와 영문 요약본 신청 가능 여부·소요 기간을 안내해 주세요.',
            'de': 'Für meine Auslandserstattung benötige ich Kasse und Aktenstelle für die offizielle E-Rechnung, Einzelaufstellung, Aktenkopien sowie Auskunft zu einem englischen Bericht.',
        }),
    ),
    HospitalBrightFaceCard(
        id='emergency_120_help',
        title_i18n=MappingProxyType({
            'en': 'Emergency 120 & Language Help Admin Card',
            'zh': '紧急 120 与语言协助行政卡',
            'fr': 'Carte d’urgence 120 & assistance linguistique',
            'ja': '緊急120通報・言語サポート依頼カード',
            'ru': 'Экстренная карточка 120 и языковая помощь',
            'es': 'Tarjeta de urgencia 120 y asistencia de idioma',
            'ko': '긴급 120 신고 및 언어 지원 요청 카드',
            'de': 'Notfall 120 & Sprachhilfe-Karte',
        }),
        subtitle_i18n=MappingProxyType({
            'en': 'Show immediately to a bystander, hotel staff, or hospital lobby desk',
            'zh': '突发紧急情况立即向身边路人、酒店前台或导医台出示',
            'fr': 'À montrer immédiatement à un passant, à l’hôtel ou à l’accueil',
            'ja': '緊急時に周囲の方・ホテル・病院案内デスクへ即座に提示',
            'ru': 'Немедленно покажите прохожему, персоналу отеля или на стойке',
            'es': 'Mostrar de inmediato a un transeúnte, recepción de hotel o vestíbulo',
            'ko': '긴급 상황 시 주변 사람·호텔 프런트·병원 안내데스크에 즉시 제시',
            'de': 'Im Notfall sofort Passanten, Hotelpersonal oder dem Empfang zeigen',
        }),
        greeting_zh='您好：',
        main_zh='紧急求助，请帮我拨打 120 医疗急救电话',
        details_zh=(
            '我是外籍访客，中文沟通有限，急需前往就近公立医院急诊科。',
            '请帮我向 120 调度中心准确报出当前中文街道地址与门牌地标。',
            '如需联系外语协助，请同步指引医院导医台或拨打当地 12345 外语热线。',
        ),
        note_zh='突发紧急情况请第一时间拨打 120，本卡仅用于急救联络与行政沟通。',
        closing_zh='谢谢！',
        traveler_gloss_i18n=MappingProxyType({
            'en': 'Urgent help: please call 120 medical ambulance for me and give our exact Chinese street address and landmark. I am a foreign visitor needing the nearest public hospital ER (and 12345 foreign-language desk if needed).',
            'zh': '紧急求助：请立即代拨 120 医疗急救电话并准确报出当前中文街道地址与地标，协助送往就近公立医院急诊科。',
            'fr': 'Urgence : veuillez appeler le 120 (ambulance) pour moi et donner l’adresse exacte en chinois. Je suis un visiteur étranger devant rejoindre les urgences publiques les plus proches.',
            'ja': '緊急のお願いです。120番（救急車）に電話して現在の正確な中国語住所を伝えてください。最寄りの公立病院救急外来へ向かう必要があります。',
            'ru': 'Срочно: пожалуйста, позвоните в скорую 120 и назовите точный адрес на китайском. Мне нужно в ближайшее государственное приёмное отделение.',
            'es': 'Urgencia: por favor llama a la ambulancia 120 e indica nuestra dirección exacta en chino. Necesito ir a urgencias del hospital público más cercano.',
            'ko': '긴급 도움 요청: 120 구급대에 전화해 현재 정확한 중국어 주소를 전달해 주세요. 가장 가까운 공립병원 응급실로 이동해야 합니다.',
            'de': 'Dringende Hilfe: Bitte rufen Sie für mich 120 (Rettungsdienst) an und nennen Sie unsere genaue chinesische Adresse. Ich muss zur nächsten staatlichen Notaufnahme.',
        }),
    ),
)


def get_hospital_show_cards(
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    if enforce_switch:
        require_care_bridge_enabled(env)
    loc = _normalize_locale(locale)
    return {
        'locale': loc,
        'cards': [
            {
                'id': c.id,
                'title': c.title_i18n[loc],
                'subtitle': c.subtitle_i18n[loc],
                'greeting_zh': c.greeting_zh,
                'main_zh': c.main_zh,
                'details_zh': list(c.details_zh),
                'note_zh': c.note_zh,
                'closing_zh': c.closing_zh,
                'traveler_gloss': c.traveler_gloss_i18n[loc],
            }
            for c in HOSPITAL_SHOW_CARDS
        ],
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
    }


def get_care_bridge_bundle(
    city: str = 'beijing',
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return full deterministic non-clinical Care Bridge administrative bundle for a city & locale."""
    if enforce_switch:
        require_care_bridge_enabled(env)
    loc = _normalize_locale(locale)
    hospitals = list_public_hospitals(city=city, locale=loc)
    peizhen = get_peizhen_standard_guide(locale=loc)
    prep = get_insurance_and_checkup_guide(locale=loc)
    hotlines = get_hotline_triage(locale=loc)
    cards = get_hospital_show_cards(locale=loc)
    return {
        'locale': loc,
        'city': hospitals['city_filter'],
        'compliance': dict(CARE_COMPLIANCE_ATTESTATION),
        'disclaimer': NON_CLINICAL_DISCLAIMER_I18N[loc],
        'adr0018_notice': ADR0018_NEUTRALITY_NOTICE_I18N[loc],
        'hospitals': hospitals['hospitals'],
        'peizhen': peizhen,
        'insurance_and_checkup': prep,
        'hotlines': hotlines['hotlines'],
        'show_cards': cards['cards'],
    }
