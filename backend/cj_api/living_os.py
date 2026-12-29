"""Build 112-B (#B04 G2C Living): Long-term China Living OS backend rules, onboarding & subscriptions.

Provides fail-closed backend capabilities for expats, international students, foreign teachers,
and long-stay residents across 8 Chinese cities (Beijing, Shanghai, Guangzhou, Shenzhen, Chengdu,
Hangzhou, Dali, Sanya):
  1. **Fail-Closed Feature Switch**:
     - `CJ_LIVING_OS_ENABLED` defaults strictly to `'off'`. Invalid values fail closed.
     - `get_city_onboarding_checklist` and `scan_lease_clauses` support `enforce_switch=True`
       (default `False` for direct/offline helpers; API handlers pass `enforce_switch=True` or
       call `require_living_os_enabled(env)` up front).
     - Commercial subscription quotes always require `CJ_LIVING_OS_ENABLED=on`,
       `CJ_COMMERCE_ENABLED=on`, and `CJ_COMMERCE_NEW_SALES_PAUSED != on`.
  2. **8-City 30-Day Newcomer Onboarding Checklists (Full 8 Languages)**:
     - Covers 24h local police accommodation registration (with pure-Chinese landlord collaboration
       card), real-name SIM card MRZ exact-name guard, expat-friendly bank branch directory notes,
       and Alipay/WeChat Pay high-limit verification across all 8 languages (`zh/en/fr/ja/ru/es/ko/de`).
  3. **12-Clause Chinese Lease Contract Red-Flag Scanner & PII Redactor (Ephemeral 24h)**:
     - Deterministic structured scanning across 12 critical rental-contract fields in all 8 languages.
     - Detects & redacts (`redact_lease_pii`) PRC IDs (excluded from bank card PAN detection),
       passport numbers, bank cards, Mainland China mobiles, and detailed residential addresses.
     - Enforces mandatory non-legal-advice disclaimer + ephemeral 24-hour burn-after-reading TTL.
  4. **G2C Living Subscription Plans (Fail-Closed Default OFF, Apple 3.1.1 / 3.1.3 Isolated)**:
     - Standard: `$6.99/month` (699 cents) or `$49.99/year` (4999 cents)
     - Expat Pro: `$12.99/month` (1299 cents) or `$99.99/year` (9999 cents)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
import re
from types import MappingProxyType
from typing import Any, Literal, Mapping

# Registered server switch (mirrored in jt/workbench/server_switches.tsv; default off, fail-closed).
SWITCH_LIVING_OS_ENABLED = 'CJ_LIVING_OS_ENABLED'
_SWITCH_COMMERCE_ENABLED = 'CJ_COMMERCE_ENABLED'
_SWITCH_NEW_SALES_PAUSED = 'CJ_COMMERCE_NEW_SALES_PAUSED'
_MODES_OFF_ON = frozenset(('off', 'on'))

SUPPORTED_LIVING_LOCALES: frozenset[str] = frozenset(('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))

EPHEMERAL_LEASE_TTL_HOURS = 24
MAX_LEASE_TEXT_CHARS = 40_000

LivingPlanTier = Literal['standard', 'expat_pro']
LivingBillingCycle = Literal['monthly', 'annual']
LivingSourceChannel = Literal['apple_iap', 'web_checkout']
LivingLegalEntity = Literal['CN_GZ', 'HK', 'US_NM']
LivingLedgerDomain = Literal['apple_iap_living', 'web_living']
ClauseSeverity = Literal['red_flag', 'missing_verify', 'present_review']


class LivingOSError(ValueError):
    """Base validation error for G2C Living operations."""


class LivingOSDisabledError(RuntimeError):
    """Raised fail-closed when G2C Living or commerce switches are off/paused."""


class LivingComplianceError(LivingOSError):
    """Raised fail-closed on non-legal/non-tax, digital-nomad, Apple 3.1.1, or PII boundary violations."""


def _normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in SUPPORTED_LIVING_LOCALES else 'en'


def _switch_is_on(name: str, env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    raw = source.get(name, 'off')
    if not isinstance(raw, str):
        return False
    normalized = raw.strip().lower()
    if normalized not in _MODES_OFF_ON:
        return False
    return normalized == 'on'


def is_living_os_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when `CJ_LIVING_OS_ENABLED=on` (strictly fail-closed)."""
    return _switch_is_on(SWITCH_LIVING_OS_ENABLED, env)


def is_living_subscription_sales_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when Living OS + master commerce are on AND new sales are not paused."""
    return (
        is_living_os_enabled(env)
        and _switch_is_on(_SWITCH_COMMERCE_ENABLED, env)
        and not _switch_is_on(_SWITCH_NEW_SALES_PAUSED, env)
    )


def require_living_os_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_living_os_enabled(env):
        raise LivingOSDisabledError('living_os_disabled_fail_closed')


def require_living_subscription_sales_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_living_subscription_sales_enabled(env):
        raise LivingOSDisabledError('living_subscription_sales_disabled_fail_closed')


# ---------------------------------------------------------------------------
# 1. Honest Compliance, Apple 3.1.1 & PII Redaction Guards (all 8 languages)
# ---------------------------------------------------------------------------

LIVING_PRIVACY_ATTESTATION: Mapping[str, object] = MappingProxyType({
    'is_legal_advice': False,
    'is_tax_advice': False,
    'is_immigration_advice': False,
    'china_has_digital_nomad_visa': False,
    'visa_free_30_allows_local_employment': False,
    'ephemeral_lease_ttl_hours': EPHEMERAL_LEASE_TTL_HOURS,
    'stored_in_long_term_memory': False,
    'eligible_for_model_training': False,
    'persisted_raw_contract': False,
})

LEASE_NON_LEGAL_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'Bilingual informational check only — not PRC legal advice. Contract scans are processed '
        'ephemerally (max 24h auto-purge), never enter long-term memory or AI training pools, and '
        'never replace a licensed PRC lawyer.'
    ),
    'zh': (
        '免责声明：本租房合同核对仅作中英对照信息辅助，不构成中国执业律师法律意见。合同扫描内容默认端侧处理或 '
        '24 小时阅后即焚，绝不进入长期记忆或模型训练池。'
    ),
    'fr': (
        'Vérification bilingue à titre informatif uniquement — ne constitue pas un avis juridique en '
        'Chine. Les analyses de bail sont éphémères (suppression automatique sous 24 h) et n’entrent '
        'jamais dans la mémoire long terme ni l’entraînement IA.'
    ),
    'ja': (
        '本チェックは中英対照の情報補助のみであり、中国弁護士による法的助言ではありません。契約書スキャンは'
        '最大24時間で自動消去され、長期記憶やAI学習データには一切入りません。'
    ),
    'ru': (
        'Только информационная проверка — не является юридической консультацией по праву КНР. '
        'Данные договора обрабатываются временно (удаление не позднее 24 ч) и никогда не попадают '
        'в долгосрочную память или обучение ИИ.'
    ),
    'es': (
        'Revisión informativa bilingüe únicamente — no constituye asesoramiento legal en China. '
        'Los escaneos de contrato son efímeros (borrado automático en máx. 24 h) y nunca entran en '
        'la memoria a largo plazo ni en el entrenamiento de IA.'
    ),
    'ko': (
        '중영 대조 정보 보조용이며 중국 공인 변호사의 법률 자문이 아닙니다. 임대차 계약 스캔 내용은 '
        '최대 24시간 내 자동 파기되며 장기 기억이나 AI 학습 데이터에 절대 포함되지 않습니다.'
    ),
    'de': (
        'Nur zweisprachige Informationshilfe — keine chinesische Rechtsberatung. Vertragsprüfungen '
        'werden flüchtig verarbeitet (Auto-Löschung nach max. 24 Std.) und gelangen niemals in das '
        'Langzeitgedächtnis oder KI-Trainingsdaten.'
    ),
})

DIGITAL_NOMAD_HONEST_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'China has no dedicated digital nomad visa. 30-day visa-free entry does not permit local '
        'employment in Mainland China. Consult official Exit-Entry guidelines or a licensed advisor.'
    ),
    'zh': (
        '诚实合规提示：中国目前无专门数字游民签证，30 天免签不可从事中国境内本地受雇工作；请严格遵守出入境管理规定。'
    ),
    'fr': (
        'La Chine ne dispose pas de visa nomade numérique dédié. Le séjour sans visa de 30 jours '
        'n’autorise pas l’emploi local en Chine continentale.'
    ),
    'ja': (
        '中国には専用のデジタルノマドビザはありません。30日間ビザ免除では中国本土での現地就労は認められません。'
    ),
    'ru': (
        'В Китае нет специальной визы цифрового кочевника. 30-дневный безвизовый въезд не разрешает '
        'местное трудоустройство в материковом Китае.'
    ),
    'es': (
        'China no cuenta con visado para nómadas digitales. La entrada sin visado de 30 días no '
        'permite el empleo local en China continental.'
    ),
    'ko': (
        '중국에는 전용 디지털 노마드 비자가 없으며, 30일 무비자 입국으로는 중국 본토 내 현지 취업이 불가합니다.'
    ),
    'de': (
        'China bietet kein spezielles Digital-Nomad-Visum an. Die 30-tägige visumfreie Einreise '
        'erlaubt keine lokale Beschäftigung in Festlandchina.'
    ),
})

IOS_LIVING_STEERING_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/living',
    'buy on web',
    'cheaper on web',
    '0% apple',
    'avoid apple',
    'bypass iap',
    '网页购买更便宜',
    '官网直充免苹果税',
)

_IOS_STEERING_SURFACES: frozenset[str] = frozenset((
    'ios', 'ios_native', 'ios_app', 'storekit', 'app_store', 'appstore',
))

# Direct personal identifier detectors for lease contract redaction & screening.
# Order matters: PRC ID (18 digits) is matched/masked BEFORE bank cards (16-19 digits) to avoid false positives.
_CN_ID_RE = re.compile(
    r'(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Za-z])'
)
_PASSPORT_LABEL_RE = re.compile(
    r'(?:(?:甲方|乙方|丙方|出租方|承租方|房东|租客)?\s*(?:护照号码|护照号|护照编号|护照)|'
    r'\bpassport\s*(?:no\.?|number|num\.?|id|#)?)'
    r'\s*[:：#]?\s*([A-Z]{1,2}\d{6,10}|\d{7,10}[A-Z]?)\b',
    re.IGNORECASE,
)
_BANK_CARD_RE = re.compile(r'(?<!\d)(?:\d[ -]?){16,19}(?!\d)')
_CN_MOBILE_RE = re.compile(r'(?<!\d)(?:\+?86[\s-]?)?1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)')
_DETAIL_ADDRESS_RE = re.compile(
    r'(?:'
    r'(?:[\u4e00-\u9fff]{2,12}(?:省|市|区|县|镇|街道)){0,3}'
    r'[\u4e00-\u9fff0-9]{1,16}(?:路|街|道|巷|弄|胡同|大道)'
    r'[0-9零一二三四五六七八九十百千]{1,6}号(?:院|楼|栋|幢|座)?'
    r'(?:[0-9A-Za-z一二三四五六七八九十]{1,6}(?:号楼|栋|幢|座|单元|层|楼|室|房|号)){1,4}'
    r'|'
    r'(?:[\u4e00-\u9fff]{2,12}(?:省|市|区|县|镇|街道)){0,3}'
    r'[\u4e00-\u9fff]{2,12}(?:小区|花园|公寓|大厦|广场|新村|家园|雅苑|名邸|公馆|里)'
    r'\s*[0-9A-Za-z一二三四五六七八九十]{1,6}(?:号楼|栋|幢|座|期)'
    r'(?:[0-9A-Za-z一二三四五六七八九十]{1,6}(?:单元|号楼|栋|层|室|房|号)){1,3}'
    r')'
)


def assert_no_ios_living_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1: all iOS surfaces must never steer Living subscriptions to Web."""
    normalized_surface = (surface or '').strip().lower()
    if normalized_surface not in _IOS_STEERING_SURFACES:
        return
    lowered = (text_or_url or '').strip().lower()
    for term in IOS_LIVING_STEERING_TERMS:
        if term in lowered:
            raise LivingComplianceError(f'apple_3_1_1_steering_prohibited: {term!r}')


def detect_lease_pii_categories(text: str) -> list[str]:
    """Detect direct personal identifiers in lease text without misclassifying PRC IDs as bank cards."""
    if not isinstance(text, str) or not text:
        return []
    categories: list[str] = []
    working = text
    if _CN_ID_RE.search(working):
        categories.append('prc_id_number')
        working = _CN_ID_RE.sub('[REDACTED_PRC_ID]', working)
    if _PASSPORT_LABEL_RE.search(working):
        categories.append('passport_number')
        working = _PASSPORT_LABEL_RE.sub('[REDACTED_PASSPORT]', working)
    if _BANK_CARD_RE.search(working):
        categories.append('bank_card_number')
        working = _BANK_CARD_RE.sub('[REDACTED_BANK_CARD]', working)
    if _CN_MOBILE_RE.search(working):
        categories.append('phone_number')
        working = _CN_MOBILE_RE.sub('[REDACTED_PHONE]', working)
    if _DETAIL_ADDRESS_RE.search(working):
        categories.append('detailed_address')
    return categories


def redact_lease_pii(text: str) -> str:
    """Redact PRC IDs, passports, bank cards, Mainland China mobiles, and detailed unit addresses."""
    if not isinstance(text, str):
        raise LivingOSError('lease_text_must_be_str')
    out = _CN_ID_RE.sub('[REDACTED_PRC_ID]', text)
    out = _PASSPORT_LABEL_RE.sub('[REDACTED_PASSPORT]', out)
    out = _BANK_CARD_RE.sub('[REDACTED_BANK_CARD]', out)
    out = _CN_MOBILE_RE.sub('[REDACTED_PHONE]', out)
    out = _DETAIL_ADDRESS_RE.sub('[REDACTED_ADDRESS]', out)
    return out


# ---------------------------------------------------------------------------
# 2. 8-City 30-Day Newcomer Onboarding Catalog (Full 8 Languages)
# ---------------------------------------------------------------------------

LIVING_CITY_ADCODES: Mapping[str, str] = MappingProxyType({
    'beijing': '110000',
    'shanghai': '310000',
    'guangzhou': '440100',
    'shenzhen': '440300',
    'chengdu': '510100',
    'hangzhou': '330100',
    'dali': '532900',
    'sanya': '460200',
})

LIVING_CITIES: tuple[str, ...] = tuple(LIVING_CITY_ADCODES.keys())

LANDLORD_POLICE_REGISTRATION_CARD_ZH = (
    '您好！我是新入住的外籍租客，根据中国出入境管理规定，入住后须在 24 小时内办理《临时住宿登记表》。'
    '请您配合提供房产证复印件及房东身份证复印件（可注明“仅限办理外籍住宿登记使用”），'
    '或通过当地公安线上小程序协助确认，不会给您增加额外麻烦。'
)


@dataclass(frozen=True)
class CityOnboardingProfile:
    city: str
    adcode: str
    names: Mapping[str, str]
    police_registration_note: Mapping[str, str]
    sim_mrz_note: Mapping[str, str]
    bank_branches_note: Mapping[str, str]
    payment_limit_note: Mapping[str, str]
    short_stay_work_warning: bool


CITY_ONBOARDING_PROFILES: Mapping[str, CityOnboardingProfile] = MappingProxyType({
    'beijing': CityOnboardingProfile(
        city='beijing',
        adcode='110000',
        names=MappingProxyType({
            'en': 'Beijing', 'zh': '北京', 'fr': 'Pékin', 'ja': '北京',
            'ru': 'Пекин', 'es': 'Pekín', 'ko': '베이징', 'de': 'Peking',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Register within 24h at your local Paichusuo or Beijing Exit-Entry online portal (Chaoyang/Haidian/Dongcheng counters handle high expat volume).',
            'zh': '入住 24 小时内可通过北京公安出入境线上平台或辖区派出所（朝阳、海淀、东城涉外窗口经验丰富）办理临时住宿登记。',
            'fr': 'Enregistrez-vous sous 24 h sur le portail en ligne de Pékin ou au poste Paichusuo de Chaoyang, Haidian ou Dongcheng.',
            'ja': '入居後24時間以内に北京出入国管理オンライン窓口、または朝陽・海淀・東城区の管轄派出所で宿泊登録してください。',
            'ru': 'Пройдите регистрацию за 24 ч через онлайн-портал Пекина или в отделении полиции районов Чаоян, Хайдянь или Дунчэн.',
            'es': 'Regístrate en 24 h en el portal en línea de Pekín o en el Paichusuo de Chaoyang, Haidian o Dongcheng.',
            'ko': '입주 후 24시간 이내에 베이징 출입국 온라인 포털 또는 차오양·하이뎬·둥청 관할 파출소에서 등록하세요.',
            'de': 'Melde dich binnen 24 Std. über das Online-Portal Peking oder beim Paichusuo in Chaoyang, Haidian oder Dongcheng an.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'At China Mobile / China Unicom flagship halls (Sanlitun, Wudaokou), verify your English name matches the passport MRZ spacing and order character-for-character.',
            'zh': '前往三里屯或五道口三大运营商营业厅办实名卡，务必核对英文姓名顺序与空格同护照 MRZ 机读码完全一致，避免后续银行开户风控拦截。',
            'fr': 'En agence China Mobile / Unicom (Sanlitun, Wudaokou), vérifiez que votre nom correspond exactement à l’ordre et aux espaces MRZ du passeport.',
            'ja': '三里屯・五道口のキャリア直営店で実名SIMを契約し、パスポートMRZの氏名順・スペースが1文字違わず一致するか確認してください。',
            'ru': 'В главных салонах China Mobile / Unicom (Саньлитунь, Удаокоу) сверьте точный порядок букв и пробелов имени со строкой MRZ паспорта.',
            'es': 'En tiendas centrales de China Mobile / Unicom (Sanlitun, Wudaokou), verifica que tu nombre coincida exactamente con el espaciado MRZ del pasaporte.',
            'ko': '싼리툰·우다오커우 통신사 직영점에서 개통하며 영문명 순서와 공백이 여권 MRZ와 완벽히 일치하는지 확인하세요.',
            'de': 'Prüfe in Hauptfilialen von China Mobile / Unicom (Sanlitun, Wudaokou), dass dein Name exakt der Pass-MRZ inklusive Leerzeichen entspricht.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou, and CMB Liangmaqiao. Bring passport, police registration slip, and Z/X permit.',
            'zh': '涉外友好网点：中国银行朝阳/三里屯支行、工商银行海淀五道口支行、招商银行亮马桥支行；带齐护照、住宿登记表与工作/学习证明。',
            'fr': 'Agences adaptées : Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou et CMB Liangmaqiao (apportez passeport, attestation police et permis Z/X).',
            'ja': '外国人対応支店：中国銀行 朝陽／三里屯、工商銀行 海淀五道口、招商銀行 亮馬橋（パスポート・宿泊登録票・Z/X許可を持参）。',
            'ru': 'Отделения для иностранцев: Bank of China Чаоян/Саньлитунь, ICBC Удаокоу и CMB Лянмацяо (возьмите паспорт, регистрацию и ВНЖ Z/X).',
            'es': 'Sucursales para extranjeros: Bank of China Chaoyang/Sanlitun, ICBC Wudaokou y CMB Liangmaqiao (lleva pasaporte, registro policial y permiso Z/X).',
            'ko': '외국인 친화 지점: 중국은행 차오양/싼리툰, 공상은행 우다오커우, 초상은행 량마차오 (여권·숙박등록표·Z/X 허가 지참).',
            'de': 'Expat-Filialen: Bank of China Chaoyang/Sanlitun, ICBC Wudaokou & CMB Liangmaqiao (Pass, Polizeimeldung & Z/X-Titel mitbringen).',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Link your new China UnionPay debit card in Alipay and WeChat Pay to unlock rent, heating, and utility bill payments above foreign-card limits.',
            'zh': '开户后在支付宝与微信绑定境内银联储蓄卡并完成护照实名升级，解除外卡单笔及年度房租/水电缴费额度限制。',
            'fr': 'Liez votre carte UnionPay locale dans Alipay et WeChat Pay pour régler loyer, chauffage et factures au-delà des plafonds étrangers.',
            'ja': '中国銀聯デビットカードをAlipay・WeChatに紐付け、外貨カード上限を気にせず家賃・暖房費・光熱費を支払えるようにします。',
            'ru': 'Привяжите местную карту UnionPay в Alipay и WeChat Pay для оплаты аренды, отопления и ЖКХ без лимитов зарубежных карт.',
            'es': 'Vincula tu tarjeta UnionPay china en Alipay y WeChat Pay para pagar alquiler, calefacción y suministros sin límites extranjeros.',
            'ko': '현지 은련 체크카드를 알리페이·위챗페이에 연동해 해외 카드 한도 제한 없이 월세·난방비·공과금을 결제하세요.',
            'de': 'Verknüpfe deine lokale UnionPay-Karte in Alipay & WeChat Pay, um Miete, Heizung und Nebenkosten über Auslandskarten-Limits hinaus zu zahlen.',
        }),
        short_stay_work_warning=False,
    ),
    'shanghai': CityOnboardingProfile(
        city='shanghai',
        adcode='310000',
        names=MappingProxyType({
            'en': 'Shanghai', 'zh': '上海', 'fr': 'Shanghai', 'ja': '上海',
            'ru': 'Шанхай', 'es': 'Shanghái', 'ko': '상하이', 'de': 'Shanghai',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Shanghai supports 24h online self-registration via the official Shanghai Public Security foreign accommodation portal; save the PDF confirmation immediately.',
            'zh': '上海支持“上海公安出入境”官方线上境外人员住宿自助申报，24 小时内提交并保存电子《临时住宿登记单》PDF。',
            'fr': 'Shanghai propose l’enregistrement en ligne sous 24 h sur le portail officiel de la police ; conservez immédiatement le PDF.',
            'ja': '上海は公式オンライン外国人宿泊登録ポータルで24時間以内に申請可能です。電子PDFを必ず保存してください。',
            'ru': 'Шанхай поддерживает онлайн-регистрацию за 24 ч через официальный портал полиции; сразу сохраните PDF-подтверждение.',
            'es': 'Shanghái permite autorregistro en línea en 24 h en el portal policial oficial; guarda de inmediato la confirmación PDF.',
            'ko': '상하이는 공식 공안 온라인 외국인 숙박 자진신고를 지원합니다. 24시간 내 신청 후 전자 PDF를 보관하세요.',
            'de': 'Shanghai bietet eine 24-Std.-Online-Selbstanmeldung über das offizielle Polizeiportal; speichere das PDF sofort ab.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Confirm your surname/given-name order at Jing’an, Xuhui, or Lujiazui carrier stores matches your passport MRZ exactly before leaving the counter.',
            'zh': '在静安、徐汇或陆家嘴运营商直营厅实名开卡，离柜前核对系统录入英文名与护照 MRZ 字符顺序及空格零偏差。',
            'fr': 'En agence à Jing’an, Xuhui ou Lujiazui, confirmez que l’ordre nom/prénom correspond exactement à la ligne MRZ du passeport.',
            'ja': '静安・徐匯・陸家嘴のキャリア直営店で契約し、窓口を出る前に氏名順とスペースがパスポートMRZと完全一致するか確認してください。',
            'ru': 'В офисах операторов в Цзинъань, Сюйхуэй или Луцзяцзуй проверьте точное совпадение порядка имени и пробелов с MRZ паспорта.',
            'es': 'En tiendas de Jing’an, Xuhui o Lujiazui, verifica que el orden y espacios de tu nombre coincidan exactamente con la zona MRZ.',
            'ko': '징안·쉬후이·루자쭈이 통신사 직영점에서 개통 시 영문 성·이름 순서와 공백이 여권 MRZ와 정확히 일치하는지 확인하세요.',
            'de': 'Bestätige in Filialen in Jing’an, Xuhui oder Lujiazui vor dem Verlassen die exakte MRZ-Schreibweise inklusive Leerzeichen.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Jing’an / Former French Concession, ICBC Lujiazui, HSBC Shanghai IFC, and CMB Xuhui.',
            'zh': '涉外友好网点：中国银行静安/淮海中路支行、工商银行陆家嘴支行、汇丰上海国金中心网点、招商银行徐汇支行。',
            'fr': 'Agences adaptées : Bank of China Jing’an / Huaihai, ICBC Lujiazui, HSBC Shanghai IFC et CMB Xuhui.',
            'ja': '外国人対応支店：中国銀行 静安／淮海中路、工商銀行 陸家嘴、HSBC上海IFC、招商銀行 徐匯支店。',
            'ru': 'Отделения для иностранцев: Bank of China Цзинъань / Хуайхай, ICBC Луцзяцзуй, HSBC Shanghai IFC и CMB Сюйхуэй.',
            'es': 'Sucursales para extranjeros: Bank of China Jing’an / Huaihai, ICBC Lujiazui, HSBC Shanghai IFC y CMB Xuhui.',
            'ko': '외국인 친화 지점: 중국은행 징안/화이하이루, 공상은행 루자쭈이, HSBC 상하이 IFC, 초상은행 쉬후이 지점.',
            'de': 'Expat-Filialen: Bank of China Jing’an / Huaihai Rd, ICBC Lujiazui, HSBC Shanghai IFC und CMB Xuhui.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Complete real-name upgrade with passport + China debit card in Alipay/WeChat to pay monthly rent, State Grid electricity, and fiber broadband.',
            'zh': '使用护照与境内储蓄卡升级支付宝/微信实名认证，顺畅支付月租、国网电费与宽带费用。',
            'fr': 'Finalisez la vérification passeport + carte locale sur Alipay/WeChat pour régler loyer, électricité State Grid et fibre.',
            'ja': 'パスポートと中国銀聯カードでAlipay・WeChatの本名認証を上げ、家賃・国家電網の電気代・光回線を円滑に支払えます。',
            'ru': 'Пройдите верификацию по паспорту и местной карте в Alipay/WeChat для оплаты аренды, света State Grid и оптоволокна.',
            'es': 'Completa la verificación con pasaporte y tarjeta china en Alipay/WeChat para pagar alquiler, luz State Grid y fibra.',
            'ko': '여권과 현지 체크카드로 알리페이·위챗페이 실명 등급을 올려 월세, 전기요금, 광랜 요금을 결제하세요.',
            'de': 'Schließe das Real-Name-Upgrade mit Pass & lokaler Karte in Alipay/WeChat für Miete, State-Grid-Strom und Glasfaser ab.',
        }),
        short_stay_work_warning=False,
    ),
    'guangzhou': CityOnboardingProfile(
        city='guangzhou',
        adcode='440100',
        names=MappingProxyType({
            'en': 'Guangzhou', 'zh': '广州', 'fr': 'Canton', 'ja': '広州',
            'ru': 'Гуанчжоу', 'es': 'Cantón', 'ko': '광저우', 'de': 'Guangzhou',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Register within 24h via Guangdong “Yue Ju” / Guangzhou police online registration or your Tianhe/Yuexiu/Haizhu local Paichusuo.',
            'zh': '入住 24 小时内通过“粤居码”/广州公安涉外住宿登记线上入口或天河、越秀、海珠辖区派出所完成登记。',
            'fr': 'Enregistrez-vous sous 24 h via le portail « Yue Ju » du Guangdong ou le Paichusuo de Tianhe, Yuexiu ou Haizhu.',
            'ja': '24時間以内に広東省「粤居碼」オンラインまたは天河・越秀・海珠区の管轄派出所で宿泊登録を完了してください。',
            'ru': 'Зарегистрируйтесь за 24 ч через сервис «Yue Ju» Гуандуна или в полиции Тяньхэ, Юэсю либо Хайчжу.',
            'es': 'Regístrate en 24 h mediante el portal «Yue Ju» de Cantón o en el Paichusuo de Tianhe, Yuexiu o Haizhu.',
            'ko': '입주 후 24시간 내에 광둥 ‘웨쥐마’ 온라인 또는 톈허·웨슈·하이주 관할 파출소에서 등록을 완료하세요.',
            'de': 'Melde dich binnen 24 Std. über das Guangdong-Portal „Yue Ju“ oder beim Paichusuo in Tianhe, Yuexiu oder Haizhu an.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Use Tianhe Zhujiang New Town or Yuexiu main carrier halls and double-check MRZ exact spelling and spaces so bank transfers do not lock.',
            'zh': '建议前往珠江新城或越秀运营商旗舰营业厅办理实名卡，确保英文全名与护照 MRZ 一字不差，防止银行卡风控锁死。',
            'fr': 'Passez par les agences principales de Zhujiang New Town ou Yuexiu en vérifiant l’orthographe exacte MRZ pour éviter tout blocage bancaire.',
            'ja': '珠江新城または越秀のキャリア旗艦店で契約し、銀行口座凍結を防ぐためパスポートMRZ表記と完全一致させてください。',
            'ru': 'Откройте SIM в центральных салонах Чжуцзян или Юэсю и проверьте точное написание MRZ, чтобы избежать блокировки банка.',
            'es': 'Usa tiendas centrales de Zhujiang New Town o Yuexiu y verifica la ortografía exacta MRZ para evitar bloqueos bancarios.',
            'ko': '주장신성 또는 웨슈 통신사 직영점에서 개통하며 은행 잠금을 막기 위해 여권 MRZ 영문명·공백 일치를 확인하세요.',
            'de': 'Nutze Hauptfilialen in Zhujiang New Town oder Yuexiu und prüfe die exakte MRZ-Schreibweise gegen Banksperren.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center, and CMB Pazhou / Tianhe.',
            'zh': '涉外友好网点：中国银行珠江新城支行、工商银行天河体育中心支行、招商银行天河/琶洲支行。',
            'fr': 'Agences adaptées : Bank of China Zhujiang New Town, ICBC Tianhe Sport Center et CMB Pazhou / Tianhe.',
            'ja': '外国人対応支店：中国銀行 珠江新城、工商銀行 天河体育中心、招商銀行 琶洲／天河支店。',
            'ru': 'Отделения для иностранцев: Bank of China Чжуцзян, ICBC Тяньхэ Спорт-центр и CMB Пачжоу / Тяньхэ.',
            'es': 'Sucursales para extranjeros: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center y CMB Pazhou / Tianhe.',
            'ko': '외국인 친화 지점: 중국은행 주장신성, 공상은행 톈허 스포츠센터, 초상은행 파저우/톈허 지점.',
            'de': 'Expat-Filialen: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center und CMB Pazhou / Tianhe.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Upgrade Alipay & WeChat Pay with your local bank card for rent, Canton metro/bus passes, and utility auto-pay.',
            'zh': '绑定广州本地银联卡完成支付宝/微信大额认证，便捷缴纳房租、水电燃气与羊城通交通费。',
            'fr': 'Améliorez Alipay et WeChat Pay avec votre carte locale pour loyer, transports de Canton et factures automatiques.',
            'ja': '広州の現地銀聯カードをAlipay・WeChatに紐付け、家賃・羊城通交通費・光熱費の自動支払いを設定しましょう。',
            'ru': 'Привяжите местную карту к Alipay и WeChat Pay для оплаты аренды, транспорта Гуанчжоу и автоплатежей ЖКХ.',
            'es': 'Vincula tu tarjeta local en Alipay y WeChat Pay para alquiler, transporte de Cantón y domiciliación de suministros.',
            'ko': '현지 은행 카드로 알리페이·위챗페이 인증을 올려 월세, 광저우 대중교통 및 공과금 자동납부를 이용하세요.',
            'de': 'Verbinde deine lokale Bankkarte mit Alipay & WeChat Pay für Miete, Nahverkehr in Guangzhou und Nebenkosten.',
        }),
        short_stay_work_warning=False,
    ),
    'shenzhen': CityOnboardingProfile(
        city='shenzhen',
        adcode='440300',
        names=MappingProxyType({
            'en': 'Shenzhen', 'zh': '深圳', 'fr': 'Shenzhen', 'ja': '深圳',
            'ru': 'Шэньчжэнь', 'es': 'Shenzhen', 'ko': '선전', 'de': 'Shenzhen',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Shenzhen supports online foreign registration through Shenzhen Police / iShenzhen channels within 24h; Shekou and Futian stations have bilingual guidance.',
            'zh': '深圳支持通过深圳公安线上通道在 24 小时内自助申报住宿登记，蛇口、福田涉外片区派出所亦提供双语指引。',
            'fr': 'Shenzhen permet l’enregistrement en ligne sous 24 h via la police / iShenzhen ; Shekou et Futian offrent une aide bilingue.',
            'ja': '深圳は公安オンライン／iShenzhenで24時間以内に登録でき、蛇口・福田の派出所では二言語案内が受けられます。',
            'ru': 'Шэньчжэнь поддерживает онлайн-регистрацию за 24 ч через полицию / iShenzhen; в Шэкоу и Футянь есть двуязычная помощь.',
            'es': 'Shenzhen ofrece registro en línea en 24 h vía policía / iShenzhen; Shekou y Futian tienen guía bilingüe.',
            'ko': '선전은 공안 온라인 / iShenzhen으로 24시간 내 등록이 가능하며 서커우·푸톈 파출소에서 이중 언어 안내를 제공합니다.',
            'de': 'Shenzhen unterstützt die 24-Std.-Online-Meldung über Polizei / iShenzhen; Shekou und Futian bieten zweisprachige Hilfe.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'At Futian CBD, Nanshan Shekou, or High-Tech Park carrier stores, verify MRZ uppercase spacing matches your passport before activating banking SMS.',
            'zh': '前往福田中心区、南山蛇口或科技园主营业厅实名开卡，确认姓名大小写与空格与护照 MRZ 完全一致。',
            'fr': 'Dans les boutiques de Futian CBD, Shekou ou Nanshan High-Tech Park, vérifiez la correspondance exacte MRZ avant d’activer les SMS bancaires.',
            'ja': '福田CBD・蛇口・南山ハイテク園区の直営店で契約し、銀行SMS登録前にMRZ大文字とスペースの一致を確認してください。',
            'ru': 'В офисах Футянь, Шэкоу или Наньшань проверьте точное совпадение заглавных букв и пробелов MRZ до подключения банковских SMS.',
            'es': 'En tiendas de Futian CBD, Shekou o Nanshan, comprueba las mayúsculas y espacios MRZ antes de activar SMS bancarios.',
            'ko': '푸톈 CBD·서커우·난산 하이테크파크 직영점에서 금융 SMS 등록 전 여권 MRZ 대문자·공백 일치를 확인하세요.',
            'de': 'Prüfe in Filialen in Futian CBD, Shekou oder Nanshan die exakte MRZ-Großschreibung vor Aktivierung von Banking-SMS.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Shekou / Sea World, CMB Headquarters Futian, ICBC Nanshan High-Tech Park.',
            'zh': '涉外友好网点：中国银行蛇口/海上世界支行、招商银行福田总行营业部、工商银行南山科技园支行。',
            'fr': 'Agences adaptées : Bank of China Shekou / Sea World, siège CMB Futian et ICBC Nanshan High-Tech Park.',
            'ja': '外国人対応支店：中国銀行 蛇口／海上世界、招商銀行 福田本店営業部、工商銀行 南山ハイテク園区支店。',
            'ru': 'Отделения для иностранцев: Bank of China Шэкоу / Sea World, головной офис CMB Футянь и ICBC Наньшань.',
            'es': 'Sucursales para extranjeros: Bank of China Shekou / Sea World, sede CMB Futian e ICBC Nanshan High-Tech Park.',
            'ko': '외국인 친화 지점: 중국은행 서커우/해상세계, 초상은행 푸톈 본점 영업부, 공상은행 난산 하이테크파크 지점.',
            'de': 'Expat-Filialen: Bank of China Shekou / Sea World, CMB Zentrale Futian und ICBC Nanshan High-Tech Park.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Bind your mainland debit card to Alipay/WeChat for high-limit rent transfers and cross-border HK-SZ commuter expenses.',
            'zh': '绑定境内储蓄卡完成支付宝与微信大额认证，覆盖房租转账及深港通勤日常大额消费。',
            'fr': 'Liez votre carte locale à Alipay/WeChat pour les virements de loyer élevés et vos trajets Shenzhen–Hong Kong.',
            'ja': '中国本土デビットカードをAlipay・WeChatに紐付け、家賃送金や深港通勤の高額決済に対応させましょう。',
            'ru': 'Привяжите местную карту к Alipay/WeChat для крупных переводов за аренду и поездок Шэньчжэнь — Гонконг.',
            'es': 'Vincula tu tarjeta china en Alipay/WeChat para alquileres de alto importe y desplazamientos Shenzhen–Hong Kong.',
            'ko': '중국 본토 체크카드를 알리페이·위챗페이에 연동해 고액 월세 이체 및 선전-홍콩 통근 지출을 해결하세요.',
            'de': 'Verbinde deine lokale Debitkarte mit Alipay/WeChat für hohe Mietzahlungen und Pendelausgaben Shenzhen–Hongkong.',
        }),
        short_stay_work_warning=True,
    ),
    'chengdu': CityOnboardingProfile(
        city='chengdu',
        adcode='510100',
        names=MappingProxyType({
            'en': 'Chengdu', 'zh': '成都', 'fr': 'Chengdu', 'ja': '成都',
            'ru': 'Чэнду', 'es': 'Chengdu', 'ko': '청두', 'de': 'Chengdu',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Complete 24h registration via Chengdu Exit-Entry online portal or Wuhou/Jinjiang/Gaoxin Paichusuo with your lease and landlord ID copy.',
            'zh': '入住 24 小时内通过成都出入境线上平台或武侯、锦江、高新区派出所提交租房合同与房东证件复印件完成登记。',
            'fr': 'Complétez l’enregistrement sous 24 h sur le portail de Chengdu ou au Paichusuo de Wuhou, Jinjiang ou Gaoxin.',
            'ja': '入居後24時間以内に成都出入国オンライン窓口、または武侯・錦江・高新区の派出所へ賃貸契約書等を持参し登録してください。',
            'ru': 'Оформите регистрацию за 24 ч на онлайн-портале Чэнду или в полиции Ухоу, Цзиньцзян либо Гаосинь с договором аренды.',
            'es': 'Completa el registro en 24 h en el portal de Chengdu o en el Paichusuo de Wuhou, Jinjiang o Gaoxin con tu contrato.',
            'ko': '입주 후 24시간 내에 청두 출입국 온라인 포털 또는 우허우·진장·가오신 파출소에서 임대차 계약서와 함께 등록하세요.',
            'de': 'Erledige die 24-Std.-Meldung über das Online-Portal Chengdu oder beim Paichusuo in Wuhou, Jinjiang oder Gaoxin.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Visit Chunxi Road or Gaoxin Tianfu carrier flagship stores and verify MRZ full name consistency (watch out for middle-name truncation).',
            'zh': '前往春熙路或高新天府运营商主厅办实名卡，特别注意中间名不可随意截断，须与护照 MRZ 字符完全一致。',
            'fr': 'En agence principale de Chunxi Road ou Gaoxin Tianfu, vérifiez l’intégralité du nom MRZ sans troncature du deuxième prénom.',
            'ja': '春熙路・高新天府のキャリア旗艦店で契約し、ミドルネームが省略されずパスポートMRZと一致するか確認してください。',
            'ru': 'В флагманских салонах Чуньси-роуд или Гаосинь проверьте полное совпадение имени MRZ без обрезки среднего имени.',
            'es': 'En tiendas centrales de Chunxi Road o Gaoxin Tianfu, comprueba el nombre completo MRZ sin recortar el segundo nombre.',
            'ko': '춘시루·가오신 톈푸 통신사 직영점에서 중간 이름이 잘리지 않도록 여권 MRZ 영문명 전체 일치를 확인하세요.',
            'de': 'Besuche Flagship-Stores an der Chunxi Road oder in Gaoxin Tianfu und achte darauf, dass kein Zweitname aus der MRZ abgeschnitten wird.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Sichuan Branch (Wuhou/Tongzilin), ICBC Chunxi Road, CMB Gaoxin Financial City.',
            'zh': '涉外友好网点：中国银行武侯/桐梓林支行、工商银行春熙路支行、招商银行高新金融城支行。',
            'fr': 'Agences adaptées : Bank of China Wuhou / Tongzilin, ICBC Chunxi Road et CMB Gaoxin Financial City.',
            'ja': '外国人対応支店：中国銀行 武侯／桐梓林、工商銀行 春熙路、招商銀行 高新金融城支店。',
            'ru': 'Отделения для иностранцев: Bank of China Ухоу / Тунцзылинь, ICBC Чуньси-роуд и CMB Гаосинь.',
            'es': 'Sucursales para extranjeros: Bank of China Wuhou / Tongzilin, ICBC Chunxi Road y CMB Gaoxin Financial City.',
            'ko': '외국인 친화 지점: 중국은행 우허우/퉁쯔린, 공상은행 춘시루, 초상은행 가오신 금융성 지점.',
            'de': 'Expat-Filialen: Bank of China Wuhou / Tongzilin, ICBC Chunxi Road und CMB Gaoxin Financial City.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Verify Alipay & WeChat Pay with passport + local UnionPay card for quarterly rent payments and utility top-ups.',
            'zh': '绑定本地银联卡完成支付宝/微信实名大额认证，支持押一付三房租与水电气充值。',
            'fr': 'Vérifiez Alipay et WeChat Pay avec passeport + carte UnionPay locale pour les loyers trimestriels et factures.',
            'ja': 'パスポートと現地銀聯カードでAlipay・WeChatを認証し、3か月ごとの家賃支払いと光熱費チャージに対応します。',
            'ru': 'Подтвердите Alipay и WeChat Pay паспортом и местной картой UnionPay для квартальной аренды и пополнения ЖКХ.',
            'es': 'Verifica Alipay y WeChat Pay con pasaporte y tarjeta UnionPay local para alquiler trimestral y recargas de suministros.',
            'ko': '여권과 현지 은련 카드로 알리페이·위챗페이를 인증해 분기별 월세 납부와 공과금 충전을 이용하세요.',
            'de': 'Verifiziere Alipay & WeChat Pay mit Pass und lokaler UnionPay-Karte für Quartalsmiete und Nebenkosten.',
        }),
        short_stay_work_warning=True,
    ),
    'hangzhou': CityOnboardingProfile(
        city='hangzhou',
        adcode='330100',
        names=MappingProxyType({
            'en': 'Hangzhou', 'zh': '杭州', 'fr': 'Hangzhou', 'ja': '杭州',
            'ru': 'Ханчжоу', 'es': 'Hangzhou', 'ko': '항저우', 'de': 'Hangzhou',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Register within 24h via Zhejiang police online accommodation reporting or Xihu/Binjiang/Yuhang Paichusuo.',
            'zh': '入住 24 小时内可通过浙江公安线上住宿申报通道或西湖、滨江、余杭辖区派出所办理《临时住宿登记表》。',
            'fr': 'Enregistrez-vous sous 24 h via le portail police du Zhejiang ou au Paichusuo de Xihu, Binjiang ou Yuhang.',
            'ja': '入居後24時間以内に浙江省公安のオンライン宿泊申告、または西湖・浜江・余杭の管轄派出所で手続きしてください。',
            'ru': 'Пройдите регистрацию за 24 ч через онлайн-портал полиции Чжэцзяна или в отделениях Сиху, Биньцзян либо Юйхан.',
            'es': 'Regístrate en 24 h en el portal policial de Zhejiang o en el Paichusuo de Xihu, Binjiang o Yuhang.',
            'ko': '입주 후 24시간 내에 저장 공안 온라인 신고 또는 시후·빈장·위항 관할 파출소에서 등록하세요.',
            'de': 'Melde dich binnen 24 Std. über das Polizeiportal Zhejiang oder beim Paichusuo in Xihu, Binjiang oder Yuhang an.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'At West Lake, Binjiang, or Future Sci-Tech City flagship halls, match passport MRZ spelling and spacing 100%.',
            'zh': '前往西湖、滨江或未来科技城运营商直营厅开卡，务必确保英文姓名拼写及空格与护照 MRZ 100% 一致。',
            'fr': 'Dans les boutiques phares de Xihu, Binjiang ou Future Sci-Tech City, alignez l’orthographe et les espaces à 100 % sur le MRZ.',
            'ja': '西湖・浜江・未来科技城の直営店で契約し、パスポートMRZのスペル・スペースと100%一致させてください。',
            'ru': 'В главных офисах у Западного озера, в Биньцзяне или Future Sci-Tech City добейтесь 100% совпадения имени с MRZ.',
            'es': 'En tiendas centrales de Xihu, Binjiang o Future Sci-Tech City, iguala al 100 % la ortografía y espacios del MRZ.',
            'ko': '시후·빈장·미래과학기술성 통신사 직영점에서 여권 MRZ 영문 철자와 공백이 100% 일치하게 등록하세요.',
            'de': 'Achte in Hauptfilialen am Westsee, in Binjiang oder der Future Sci-Tech City auf 100%ige MRZ-Übereinstimmung.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China West Lake / Xihu, ICBC Binjiang, CMB Qianjiang New City.',
            'zh': '涉外友好网点：中国银行西湖支行、工商银行滨江支行、招商银行钱江新城支行。',
            'fr': 'Agences adaptées : Bank of China Xihu (Lac de l’Ouest), ICBC Binjiang et CMB Qianjiang New City.',
            'ja': '外国人対応支店：中国銀行 西湖、工商銀行 浜江、招商銀行 銭江新城支店。',
            'ru': 'Отделения для иностранцев: Bank of China Сиху, ICBC Биньцзян и CMB Цяньцзян.',
            'es': 'Sucursales para extranjeros: Bank of China Xihu, ICBC Binjiang y CMB Qianjiang New City.',
            'ko': '외국인 친화 지점: 중국은행 시후, 공상은행 빈장, 초상은행 첸장신성 지점.',
            'de': 'Expat-Filialen: Bank of China Westsee (Xihu), ICBC Binjiang und CMB Qianjiang New City.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Link your Hangzhou UnionPay card to Alipay/WeChat for rent, smart electricity meters, and Zhejiang public transit.',
            'zh': '完成支付宝与微信大额认证并绑定本地储蓄卡，便捷缴纳房租、智能电表充值与公共交通费用。',
            'fr': 'Liez votre carte UnionPay de Hangzhou à Alipay/WeChat pour loyer, compteurs électriques et transports du Zhejiang.',
            'ja': '杭州の銀聯カードをAlipay・WeChatに紐付け、家賃・スマート電力計チャージ・浙江省公共交通の支払いを円滑にします。',
            'ru': 'Привяжите карту UnionPay Ханчжоу к Alipay/WeChat для оплаты аренды, умных электросчётчиков и транспорта Чжэцзяна.',
            'es': 'Vincula tu tarjeta UnionPay de Hangzhou en Alipay/WeChat para alquiler, contadores eléctricos y transporte de Zhejiang.',
            'ko': '항저우 은련 카드를 알리페이·위챗페이에 연동해 월세, 스마트 전기 계량기 충전, 저장 대중교통을 이용하세요.',
            'de': 'Verbinde deine Hangzhou-UnionPay-Karte mit Alipay/WeChat für Miete, Smart-Stromzähler und Nahverkehr in Zhejiang.',
        }),
        short_stay_work_warning=False,
    ),
    'dali': CityOnboardingProfile(
        city='dali',
        adcode='532900',
        names=MappingProxyType({
            'en': 'Dali', 'zh': '大理', 'fr': 'Dali', 'ja': '大理',
            'ru': 'Дали', 'es': 'Dali', 'ko': '달리', 'de': 'Dali',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Register within 24h at Dali Ancient Town or Xiaguan local Paichusuo if staying in a private rental or guesthouse without automated hotel reporting.',
            'zh': '若入住民宿或私人长租院落（非自动联网酒店），须于 24 小时内携房东材料前往大理古城或下关辖区派出所办理登记。',
            'fr': 'Pour une location privée ou maison d’hôtes sans déclaration automatique, présentez-vous sous 24 h au Paichusuo de Dali ou Xiaguan.',
            'ja': '自動連携のない民間宿や長期賃貸では、入居後24時間以内に大理古城または下関の管轄派出所で窓口登録が必要です。',
            'ru': 'При проживании в частной аренде или гостевом доме без автоотчёта зарегистрируйтесь за 24 ч в полиции Старого города Дали или Сягуань.',
            'es': 'En alquileres privados o casas sin registro automático, regístrate en persona en 24 h en el Paichusuo de Dali Antiguo o Xiaguan.',
            'ko': '자동 신고가 없는 민박이나 개인 장기 숙소는 입주 후 24시간 내에 달리 고성 또는 샤관 파출소를 방문해 등록해야 합니다.',
            'de': 'Bei Privatunterkünften ohne automatische Hotelmeldung musst du dich binnen 24 Std. beim Paichusuo in Dali Altstadt oder Xiaguan anmelden.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Use Xiaguan or Dali Ancient Town official China Mobile / China Unicom business halls and double-check MRZ exact name entry.',
            'zh': '前往下关或大理古城运营商直营主营业厅办理实名卡，核对护照 MRZ 英文姓名零偏差。',
            'fr': 'Utilisez les agences officielles China Mobile / Unicom de Xiaguan ou Dali Antiguo et vérifiez l’exactitude du nom MRZ.',
            'ja': '下関または大理古城の中国移動・聯通直営店で契約し、パスポートMRZ氏名の完全一致を確認してください。',
            'ru': 'Оформите SIM в официальных салонах China Mobile / Unicom в Сягуань или Старом городе Дали со строгой сверкой MRZ.',
            'es': 'Acude a tiendas oficiales de China Mobile / Unicom en Xiaguan o Dali Antiguo y verifica el nombre exacto MRZ.',
            'ko': '샤관 또는 달리 고성의 차이나모바일·유니콤 공식 직영점에서 개통하고 여권 MRZ 영문명 일치를 확인하세요.',
            'de': 'Nutze offizielle Filialen von China Mobile / Unicom in Xiaguan oder Dali Altstadt und prüfe die exakte MRZ-Eingabe.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Dali Prefecture Main Branch (Xiaguan) and ICBC Xiaguan Main Branch. Note: short-stay visa-free visitors usually cannot open full local payroll accounts.',
            'zh': '涉外友好网点：中国银行大理州分行（下关）、工商银行下关主营业部；提示：30 天免签短期旅居者通常无法开立工资结算类账户。',
            'fr': 'Guichets principaux : Bank of China Dali (Xiaguan) et ICBC Xiaguan. Les séjours sans visa de 30 j n’ouvrent généralement pas de compte salaire.',
            'ja': '主要窓口：中国銀行 大理州支店（下関）・工商銀行 下関本店。30日ビザ免除の短期滞在では給与口座開設は通常できません。',
            'ru': 'Основные отделения: Bank of China Дали (Сягуань) и ICBC Сягуань. По 30-дневному безвизу зарплатные счета обычно не открывают.',
            'es': 'Oficinas principales: Bank of China Dali (Xiaguan) e ICBC Xiaguan. Estancias sin visado de 30 d suelen no permitir cuentas nómina.',
            'ko': '주요 지점: 중국은행 달리주 지점(샤관), 공상은행 샤관 본점. 30일 무비자 단기 체류자는 보통 급여 계좌 개설이 어렵습니다.',
            'de': 'Hauptfilialen: Bank of China Dali (Xiaguan) & ICBC Xiaguan. Mit 30-Tage-Visumfrei-Aufenthalt sind Gehaltskonten meist nicht möglich.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Verify passport identity in Alipay/WeChat early for monthly courtyard stays, café co-working passes, and utility bills. Remember: 30-day visa-free entry does not allow local China employment.',
            'zh': '提前完成护照实名认证便于支付大理院落住宿与日常开销；切记中国无专门数字游民签证，30 天免签不可从事境内受雇工作。',
            'fr': 'Vérifiez votre passeport dans Alipay/WeChat pour votre logement et vos factures. Rappel : le séjour sans visa de 30 j interdit l’emploi local en Chine.',
            'ja': '長期滞在費や光熱費のため早めにAlipay・WeChatのパスポート認証を完了してください（30日ビザ免除では中国での現地就労不可）。',
            'ru': 'Заранее верифицируйте паспорт в Alipay/WeChat для оплаты жилья и счетов. Помните: 30-дневный безвиз не разрешает найм в Китае.',
            'es': 'Verifica tu pasaporte en Alipay/WeChat para pagar estancias y facturas. Recuerda: los 30 días sin visado no autorizan empleo local en China.',
            'ko': '달리 장기 숙박과 공과금 결제를 위해 알리페이·위챗페이 여권 인증을 미리 마치세요(30일 무비자 현지 취업 불가 유의).',
            'de': 'Verifiziere deinen Pass früh in Alipay/WeChat für Unterkunft und Nebenkosten. Hinweis: 30 Tage visumfrei erlauben keine lokale Arbeit in China.',
        }),
        short_stay_work_warning=True,
    ),
    'sanya': CityOnboardingProfile(
        city='sanya',
        adcode='460200',
        names=MappingProxyType({
            'en': 'Sanya', 'zh': '三亚', 'fr': 'Sanya', 'ja': '三亜',
            'ru': 'Санья', 'es': 'Sanya', 'ko': '싼야', 'de': 'Sanya',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Hotels report automatically, but private coastal apartment rentals in Dadonghai/Sanya Bay/Haitang Bay require 24h registration at the local Paichusuo.',
            'zh': '酒店一般自动上传登记；若长租大东海、三亚湾或海棠湾私人公寓，须于 24 小时内凭房东证明到辖区派出所登记。',
            'fr': 'Les hôtels déclarent automatiquement ; pour un appartement privé (Dadonghai, baie de Sanya, Haitang), inscrivez-vous sous 24 h au Paichusuo.',
            'ja': 'ホテルは自動報告ですが、大東海・三亜湾・海棠湾の民間マンション賃貸は24時間以内に管轄派出所での登録が必要です。',
            'ru': 'Отели регистрируют сами, но при аренде частных апартаментов (Дадунхай, бухта Санья, Хайтан) обязательна регистрация в полиции за 24 ч.',
            'es': 'Los hoteles reportan automáticamente; en apartamentos privados (Dadonghai, bahía de Sanya, Haitang) regístrate en 24 h en el Paichusuo.',
            'ko': '호텔은 자동 신고되지만 다둥하이·싼야만·하이탕만 개인 아파트 임대 시 24시간 내에 관할 파출소 방문 등록이 필요합니다.',
            'de': 'Hotels melden automatisch; bei Privatapartments (Dadonghai, Sanya Bay, Haitang Bay) ist binnen 24 Std. die Anmeldung beim Paichusuo nötig.',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Visit Jiyang / Tianya main carrier halls in downtown Sanya and verify your English name matches the passport MRZ character-for-character.',
            'zh': '前往三亚市区吉阳/天涯主营业厅办实名卡，确认英文姓名拼写及空格与护照 MRZ 完全一致。',
            'fr': 'Rendez-vous dans les agences principales de Jiyang ou Tianya à Sanya et vérifiez la correspondance exacte MRZ du passeport.',
            'ja': '三亜市中心部の吉陽・天涯にあるキャリア直営店で契約し、パスポートMRZ氏名との完全一致を確認してください。',
            'ru': 'Обратитесь в главные салоны Цзиян или Тянья в центре Саньи и сверьте имя со строкой MRZ паспорта буква в букву.',
            'es': 'Acude a las tiendas centrales de Jiyang o Tianya en Sanya y comprueba la coincidencia exacta con el MRZ del pasaporte.',
            'ko': '싼야 시내 지양·톈야 통신사 직영점에서 개통하며 여권 MRZ 영문명·공백과 한 글자도 틀리지 않는지 확인하세요.',
            'de': 'Besuche die Hauptfilialen in Jiyang oder Tianya im Zentrum von Sanya und prüfe die exakte MRZ-Schreibweise.',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Sanya Main Branch (Jiefang Rd) and ICBC Sanya Main Branch. Hainan FTP work/residence permit holders bring full permit packets.',
            'zh': '涉外友好网点：中国银行三亚分行（解放路）、工商银行三亚主营业部；海南自贸港工作/居留许可持有人请携全套证明办理。',
            'fr': 'Guichets principaux : Bank of China Sanya (Jiefang Rd) et ICBC Sanya. Les titulaires de permis Hainan FTP doivent apporter leur dossier complet.',
            'ja': '主要窓口：中国銀行 三亜支店（解放路）・工商銀行 三亜本店。海南自由貿易港の就労・居留許可書類を一式ご持参ください。',
            'ru': 'Основные отделения: Bank of China Санья (Цзефан-роуд) и ICBC Санья. Владельцам ВНЖ Хайнань нужен полный пакет документов.',
            'es': 'Oficinas principales: Bank of China Sanya (Jiefang Rd) e ICBC Sanya. Quienes tengan permiso Hainan FTP deben llevar el paquete completo.',
            'ko': '주요 지점: 중국은행 싼야 지점(제팡루), 공상은행 싼야 본점. 하이난 자유무역항 취업·거류 허가 보유자는 전체 서류를 지참하세요.',
            'de': 'Hauptfilialen: Bank of China Sanya (Jiefang Rd) & ICBC Sanya. Inhaber von Hainan-FTP-Titeln bringen alle Unterlagen mit.',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Complete Alipay/WeChat passport verification for apartment utilities and coastal living. Remember: Hainan visa-free stays prohibit local employment without a Z work permit.',
            'zh': '完成支付宝与微信实名升级便于日常水电与物业缴费；切记海南免签停留同样不可未经许可从事境内受雇工作。',
            'fr': 'Validez votre passeport sur Alipay/WeChat pour vos factures. Rappel : les séjours sans visa à Hainan interdisent l’emploi local sans permis Z.',
            'ja': '光熱費・管理費のためAlipay・WeChatのパスポート認証を完了してください（海南ビザ免除もZ就労許可なしでの現地就労不可）。',
            'ru': 'Пройдите верификацию паспорта в Alipay/WeChat для ЖКХ. Помните: безвиз Хайнаня запрещает местную работу без визы Z.',
            'es': 'Verifica tu pasaporte en Alipay/WeChat para suministros. Recuerda: las estancias sin visado en Hainan prohíben empleo local sin permiso Z.',
            'ko': '공과금·관리비 결제를 위해 알리페이·위챗페이 여권 인증을 완료하세요(하이난 무비자도 Z 허가 없이 현지 취업 불가).',
            'de': 'Schließe die Pass-Verifizierung in Alipay/WeChat für Nebenkosten ab. Hinweis: Hainan-Visumfrei erlaubt keine lokale Arbeit ohne Z-Titel.',
        }),
        short_stay_work_warning=True,
    ),
})


def get_city_onboarding_checklist(
    city: str,
    *,
    locale: str = 'en',
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Return the 8-language 30-day newcomer onboarding checklist for one of the 8 Living cities.

    Pass `enforce_switch=True` in API routes to fail closed when `CJ_LIVING_OS_ENABLED` is off.
    """
    if enforce_switch:
        require_living_os_enabled(env)
    if not isinstance(city, str):
        raise LivingOSError('city_invalid')
    slug = city.strip().lower()
    profile = CITY_ONBOARDING_PROFILES.get(slug)
    if profile is None:
        raise LivingOSError(f'unsupported_living_city: {city!r}')
    loc = _normalize_locale(locale)
    return {
        'city': profile.city,
        'adcode': profile.adcode,
        'city_name': profile.names[loc],
        'locale': loc,
        'steps': [
            {
                'id': f'{profile.city}.police-registration-24h',
                'order': 1,
                'category': 'police_registration',
                'detail': profile.police_registration_note[loc],
                'landlord_brightface_zh': LANDLORD_POLICE_REGISTRATION_CARD_ZH,
            },
            {
                'id': f'{profile.city}.sim-mrz-match',
                'order': 2,
                'category': 'sim_mrz',
                'detail': profile.sim_mrz_note[loc],
            },
            {
                'id': f'{profile.city}.expat-bank-branch',
                'order': 3,
                'category': 'bank_account',
                'detail': profile.bank_branches_note[loc],
            },
            {
                'id': f'{profile.city}.payment-high-limit',
                'order': 4,
                'category': 'payment_limit',
                'detail': profile.payment_limit_note[loc],
            },
        ],
        'short_stay_work_warning': profile.short_stay_work_warning,
        'honest_compliance_notice': DIGITAL_NOMAD_HONEST_NOTICE_I18N[loc],
        'privacy_attestation': dict(LIVING_PRIVACY_ATTESTATION),
    }


# ---------------------------------------------------------------------------
# 3. 12-Clause Chinese Lease Contract Red-Flag Scanner Rules (8 Languages, Ephemeral 24h)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LeaseClauseRule:
    id: str
    number: int
    titles: Mapping[str, str]
    presence_pattern: re.Pattern[str]
    red_flag_pattern: re.Pattern[str]
    guidance: Mapping[str, str]
    polite_zh: str


LEASE_RED_FLAG_RULES: tuple[LeaseClauseRule, ...] = (
    LeaseClauseRule(
        id='monthly_rent_and_currency',
        number=1,
        titles=MappingProxyType({
            'en': 'Monthly rent, currency & tax inclusion',
            'zh': '月租金、币种与含税说明',
            'fr': 'Loyer mensuel fixe, devise (RMB) et fiscalité',
            'ja': '月額家賃・通貨（人民元）・税込区分',
            'ru': 'Ежемесячная аренда, валюта (RMB) и налоги',
            'es': 'Renta mensual, moneda (RMB) e impuestos',
            'ko': '월세 금액·위안화(RMB) 표기 및 세금 포함 여부',
            'de': 'Monatsmiete, Währung (RMB) & Steuerregelung',
        }),
        presence_pattern=re.compile(r'月租金|房租|租金为|人民币|RMB|CNY', re.IGNORECASE),
        red_flag_pattern=re.compile(r'租金(?:随时|单方)调整|口头约定租金|不含任何费用明细'),
        guidance=MappingProxyType({
            'en': 'Rent amount should be fixed in RMB for the full lease term without unilateral mid-lease hikes.',
            'zh': '合同中疑似允许单方调整租金或金额不明，应明确租期内固定人民币月租金。',
            'fr': 'Le loyer doit être fixé en RMB pour toute la durée du bail sans hausse unilatérale.',
            'ja': '契約期間中の人民元家賃を固定とし、一方的な途中値上げ条項がないか確認してください。',
            'ru': 'Сумма аренды в RMB должна быть фиксирована на весь срок без одностороннего повышения.',
            'es': 'La renta en RMB debe quedar fija todo el plazo sin subidas unilaterales a mitad de contrato.',
            'ko': '계약 전체 기간의 위안화 월세가 고정되어야 하며 일방적 중도 인상 조항을 피해야 합니다.',
            'de': 'Die Miete in RMB muss für die gesamte Laufzeit ohne einseitige Erhöhungen festgeschrieben sein.',
        }),
        polite_zh='您好，请问合同里的月租金（人民币）在租期内是否固定不变？方便把具体金额写清楚吗？',
    ),
    LeaseClauseRule(
        id='deposit_ratio_and_refund',
        number=2,
        titles=MappingProxyType({
            'en': 'Deposit ratio & refund timeline',
            'zh': '押金比例与退租退还时限',
            'fr': 'Montant du dépôt et délai de restitution',
            'ja': '敷金（押金）割合と返還期限',
            'ru': 'Размер залога и срок возврата',
            'es': 'Proporción de fianza y plazo de devolución',
            'ko': '보증금 비율 및 퇴실 환급 기한',
            'de': 'Kautionshöhe & Rückzahlungsfrist',
        }),
        presence_pattern=re.compile(r'押金|保证金|押一|押二'),
        red_flag_pattern=re.compile(
            r'押金(?:概|一律|均)?不(?:予)?退(?:还)?|没收(?:全部)?押金|押[三四34]|'
            r'退租后(?:30|60|90)天以上退还|无条件扣除押金'
        ),
        guidance=MappingProxyType({
            'en': 'Standard deposit is 1 month (occasionally 2). Reject blanket forfeiture or vague refund timelines.',
            'zh': '常规为押一（少数押二），警惕“押金不退/不予退还”“没收全部押金”或退还时限过长条款，建议写明验收后 3–7 个工作日退还。',
            'fr': 'Le standard est 1 mois (parfois 2). Refusez la confiscation générale ou les délais vagues.',
            'ja': '通常は1か月分（稀に2か月分）です。「返還不可」や曖昧な返金期限は避け、3〜7営業日以内の返還を明記してください。',
            'ru': 'Обычно залог равен 1 месяцу (реже 2). Исключите безоговорочное удержание и пропишите возврат за 3–7 рабочих дней.',
            'es': 'Lo normal es 1 mes (a veces 2). Rechaza la pérdida automática de fianza y fija devolución en 3–7 días hábiles.',
            'ko': '보통 1개월치(드물게 2개월)이며 ‘보증금 환불 불가’ 문구를 거부하고 3~7영업일 내 환급 기한을 명시하세요.',
            'de': 'Üblich ist 1 Monat (selten 2). Lehne pauschalen Kautionsverfall ab und vereinbare Rückzahlung binnen 3–7 Werktagen.',
        }),
        polite_zh='您好，请问退租验收无损坏后，押金能否写明在 7 个工作日内退回给我？',
    ),
    LeaseClauseRule(
        id='payment_cycle',
        number=3,
        titles=MappingProxyType({
            'en': 'Payment cycle (Pay-3 / Pay-1) & late fee cap',
            'zh': '付款周期（押一付三/付一）与逾期上限',
            'fr': 'Rythme de paiement et plafond de pénalité',
            'ja': '支払サイクル（付三・月払）と遅延金上限',
            'ru': 'График оплаты и предел пени за просрочку',
            'es': 'Ciclo de pago y tope de recargo por retraso',
            'ko': '납부 주기(분기·월납) 및 연체 위약금 상한',
            'de': 'Zahlungsrhythmus & Verzugsgebühren-Obergrenze',
        }),
        presence_pattern=re.compile(r'付三|付一|付二|付六|按季|按月|支付周期|交租日'),
        red_flag_pattern=re.compile(
            r'年付|一次性付清全年|逾期1天即解除合同|'
            r'逾期(?:每日|每天)(?:收取|加收|按)?(?:[1-9]\d*(?:\.\d+)?%|0\.[5-9]\d*%|千分之[五六七八九十5-9])'
        ),
        guidance=MappingProxyType({
            'en': 'Check whether upfront Pay-6/annual payment or excessive daily late penalties (>=0.5%/day) appear.',
            'zh': '注意是否要求年付或设定过高日违约金（如日息 0.5%/1%/千分之五），建议明确 3–5 天宽限期与合理违约金上限。',
            'fr': 'Vérifiez l’absence d’exigence annuelle ou de pénalités journalières excessives (>=0,5 %/j).',
            'ja': '年一括払いや高額な日割遅延金（0.5%・1%/日など）がないか確認し、3〜5日の猶予期間を設けてください。',
            'ru': 'Проверьте отсутствие требования оплаты за год и завышенных пеней (>=0,5% в день); добавьте 3–5 дней запаса.',
            'es': 'Revisa que no exijan pago anual ni recargos diarios abusivos (>=0,5 %/día) y pacta 3–5 días de margen.',
            'ko': '연간 일시불 요구나 과도한 일별 연체료(0.5%/1% 이상) 여부를 확인하고 3~5일 유예 기간을 협의하세요.',
            'de': 'Prüfe auf Jahresvorauszahlung oder überhöhte tägliche Verzugsgebühren (>=0,5 %/Tag) und vereinbare 3–5 Tage Kulanz.',
        }),
        polite_zh='您好，请问租金能否改为押一付三或按月支付，并写明 3 至 5 天付款宽限期？',
    ),
    LeaseClauseRule(
        id='property_management_and_utilities',
        number=4,
        titles=MappingProxyType({
            'en': 'Property management fee, heating & utility rates',
            'zh': '物业费、取暖费与民水民电标准',
            'fr': 'Charges de copropriété, chauffage et tarifs eau/élec',
            'ja': '管理費・暖房費・民用水道光熱費基準',
            'ru': 'Взносы УК, отопление и жилые тарифы ЖКХ',
            'es': 'Comunidad, calefacción y tarifas residenciales',
            'ko': '관리비·난방비 및 주거용 수도·전기 요금 기준',
            'de': 'Hausgeld, Heizkosten & Wohntarif für Strom/Wasser',
        }),
        presence_pattern=re.compile(r'物业费|水费|电费|燃气|取暖费|暖气|宽带'),
        red_flag_pattern=re.compile(
            r'商水商电|商业水电|水电(?:按|参照)?商业(?:标准|价格)?计费|按商业(?:用电|用水|标准)|'
            r'全部由乙方承担物业费和取暖费|水电按房东指定价格'
        ),
        guidance=MappingProxyType({
            'en': 'Confirm whether utilities are residential or expensive commercial rates, and who pays management/heating fees.',
            'zh': '警惕商水商电或按商业标准高价计费，并核对物业费与北方取暖费由房东还是租客承担。',
            'fr': 'Confirmez le tarif résidentiel (non commercial) de l’eau/électricité ainsi que la prise en charge du syndic et du chauffage.',
            'ja': '割高な商業用水道・電気料金でないか確認し、管理費・暖房費の負担者を明記してください。',
            'ru': 'Проверьте, что вода и электричество по жилому, а не коммерческому тарифу, и уточните оплату УК и отопления.',
            'es': 'Confirma tarifa residencial (no comercial) para agua/luz y quién asume gastos de comunidad y calefacción.',
            'ko': '비싼 상업용 수도·전기 요금인지 확인하고 관리비와 난방비 부담 주체를 계약서에 명시하세요.',
            'de': 'Prüfe auf teure Gewerbetarife für Strom/Wasser und kläre schriftlich, wer Hausgeld und Heizkosten trägt.',
        }),
        polite_zh='您好，请问这套房是民水民电吗？物业费和取暖费由哪一方承担，方便写进合同里吗？',
    ),
    LeaseClauseRule(
        id='early_termination_penalty',
        number=5,
        titles=MappingProxyType({
            'en': 'Early termination penalty & sublease option',
            'zh': '提前退租罚则与转租条款',
            'fr': 'Pénalité de résiliation anticipée et cession de bail',
            'ja': '途中解約ペナルティと転貸（引き継ぎ）条項',
            'ru': 'Штраф за досрочный выезд и право перенайма',
            'es': 'Penalización por salida anticipada y cesión',
            'ko': '중도 퇴실 위약금 및 후임 승계 조건',
            'de': 'Vorzeitige Kündigung & Nachmieter-Regelung',
        }),
        presence_pattern=re.compile(r'提前退租|提前解除|解约|转租|违约金'),
        red_flag_pattern=re.compile(
            r'支付剩余全部租金|(?:赔付|支付|扣除)(?:两|二|2|三|3)个月(?:房租|租金)|严禁转租且不退任何费用'
        ),
        guidance=MappingProxyType({
            'en': 'Watch out for penalties demanding 2+ months rent or all remaining rent; negotiate 30-day notice or approved subletting.',
            'zh': '警惕“赔付 2 个月以上房租”或“赔付剩余全部租金”条款，建议约定提前 30 天通知或经房东同意协助转租。',
            'fr': 'Méfiez-vous des pénalités de 2 mois ou de tous les loyers restants ; négociez un préavis de 30 j ou un remplaçant.',
            'ja': '2か月分以上や残期間全額の違約金に注意し、30日前通知または大家承認の引き継ぎを交渉してください。',
            'ru': 'Избегайте штрафов в 2+ месяца или всей оставшейся аренды; согласуйте уведомление за 30 дней или замену жильца.',
            'es': 'Cuida penalizaciones de 2+ meses o toda la renta restante; negocia aviso de 30 días o sustituto aprobado.',
            'ko': '2개월치 이상 또는 잔여 월세 전액 배상 조항을 주의하고 30일 전 통지나 후임 세입자 승계를 협의하세요.',
            'de': 'Achte auf Strafen von 2+ Monatsmieten oder aller Restmieten; verhandle 30 Tage Frist oder Nachmieter.',
        }),
        polite_zh='您好，如果因工作变动需提前退租，提前 30 天通知并协助找到新租客，能否按约定退还押金？',
    ),
    LeaseClauseRule(
        id='police_registration_cooperation',
        number=6,
        titles=MappingProxyType({
            'en': 'Written landlord cooperation for 24h police registration',
            'zh': '房东配合办理 24h 派出所住宿登记',
            'fr': 'Coopération écrite du bailleur pour la police (24 h)',
            'ja': '24時間派出所宿泊登録への大家協力の明記',
            'ru': 'Письменное содействие хозяина в регистрации (24 ч)',
            'es': 'Cooperación escrita del propietario para registro 24 h',
            'ko': '24시간 파출소 숙박 등록 집주인 협조 명기',
            'de': 'Schriftliche Vermieter-Mithilfe zur 24-Std.-Polizeimeldung',
        }),
        presence_pattern=re.compile(r'住宿登记|派出所|境外人员|外籍(?:人士|人员)?(?:住宿)?登记|居住登记'),
        red_flag_pattern=re.compile(
            r'(?:不|不可|不得|无法|拒绝|拒不)(?:配合)?(?:办理)?(?:外籍(?:人士|人员)?|境外人员)?(?:临时)?(?:住宿)?登记|'
            r'拒不提供房产证|自行解决派出所登记'
        ),
        guidance=MappingProxyType({
            'en': 'Foreign residents must register within 24 hours; never sign a lease where the landlord refuses registration documents.',
            'zh': '外籍租客依法须 24 小时内办派出所登记，凡写明“不配合/不可办理外籍人士住宿登记”均属高风险红旗条款。',
            'fr': 'L’enregistrement policier sous 24 h est obligatoire pour les étrangers ; ne signez jamais si le bailleur refuse.',
            'ja': '外国人は入居後24時間以内の宿泊登録が法定です。登録不可や協力拒否が書かれた契約は署名しないでください。',
            'ru': 'Регистрация в полиции за 24 ч обязательна для иностранцев; не подписывайте договор при отказе хозяина.',
            'es': 'El registro policial en 24 h es obligatorio para extranjeros; nunca firmes si el propietario niega la colaboración.',
            'ko': '외국인은 입주 후 24시간 내 숙박 등록이 필수이므로 등록 불가·협조 거부 조항이 있으면 절대 계약하지 마세요.',
            'de': 'Ausländische Mieter müssen sich binnen 24 Std. polizeilich melden; unterschreibe niemals bei verweigerter Mithilfe.',
        }),
        polite_zh='您好，我需要依法办理 24 小时派出所临时住宿登记，方便在合同里写明您配合提供相关材料吗？',
    ),
    LeaseClauseRule(
        id='ownership_and_sublease_verification',
        number=7,
        titles=MappingProxyType({
            'en': 'Property ownership deed & sub-landlord authorization',
            'zh': '房屋权属证明与二房东授权核验',
            'fr': 'Titre de propriété et mandat de sous-location',
            'ja': '不動産権利証と又貸し（二房東）委任状の確認',
            'ru': 'Свидетельство о собственности и доверенность субаренды',
            'es': 'Escritura de propiedad y autorización de subarriendo',
            'ko': '부동산 등기증 및 전대인(얼팡둥) 서면 위임장 확인',
            'de': 'Eigentumsurkunde & Untervermietungs-Vollmacht',
        }),
        presence_pattern=re.compile(r'房产证|不动产权证|产权人|委托书|转租授权'),
        red_flag_pattern=re.compile(r'二房东无授权|无法提供产权证|口头授权转租|不提供房产证'),
        guidance=MappingProxyType({
            'en': 'Always verify the landlord’s property deed or written owner authorization if renting from a sub-landlord.',
            'zh': '签约前须核验不动产权证或产权房东书面转租授权书，防范无权二房东跑路风险。',
            'fr': 'Vérifiez toujours le titre de propriété ou le mandat écrit du propriétaire avant de verser le dépôt.',
            'ja': '契約前に不動産権利証、または又貸し（二房東）の場合は所有者の書面委任状を必ず確認してください。',
            'ru': 'До оплаты залога сверьте свидетельство о собственности или письменную доверенность владельца.',
            'es': 'Comprueba siempre la escritura o autorización escrita del propietario antes de pagar la fianza.',
            'ko': '보증금 송금 전 반드시 부동산 등기증 또는 소유주의 서면 전대 동의서를 확인하세요.',
            'de': 'Prüfe vor Kautionszahlung stets die Eigentumsurkunde oder eine schriftliche Vollmacht des Eigentümers.',
        }),
        polite_zh='您好，为了双方安心，签约前方便看一下不动产权证或房主书面委托授权书吗？',
    ),
    LeaseClauseRule(
        id='agency_fee_and_hidden_charges',
        number=8,
        titles=MappingProxyType({
            'en': 'Agency commission & hidden service/cleaning fees',
            'zh': '中介费归属与隐藏服务/保洁费',
            'fr': 'Frais d’agence et frais cachés de service/ménage',
            'ja': '仲介手数料と隠れたサービス・退去清掃費',
            'ru': 'Комиссия агента и скрытые сборы за обслуживание/уборку',
            'es': 'Comisión de agencia y cargos ocultos de limpieza',
            'ko': '중개 수수료 및 숨겨진 관리·퇴실 청소비',
            'de': 'Maklerprovision & versteckte Service-/Reinigungskosten',
        }),
        presence_pattern=re.compile(r'中介费|佣金|居间服务费|服务费|保洁费'),
        red_flag_pattern=re.compile(r'退租强制收取高额保洁费|每年重复收取中介费|额外管理服务费|卫生折旧费'),
        guidance=MappingProxyType({
            'en': 'Check for recurring annual agency fees or mandatory non-itemized move-out cleaning charges.',
            'zh': '警惕续租仍重复收中介费、强制高额退房保洁费或名目不明的管理服务费。',
            'fr': 'Vérifiez l’absence de frais d’agence répétés chaque année ou de ménage de sortie forfaitaire abusif.',
            'ja': '更新ごとの再仲介料や高額な強制退去清掃費が紛れ込んでいないか確認してください。',
            'ru': 'Убедитесь, что нет ежегодной повторной комиссии агента и завышенной обязательной уборки при выезде.',
            'es': 'Comprueba que no cobren comisión anual repetida ni cargos obligatorios abusivos de limpieza al salir.',
            'ko': '갱신 시 중개비 재청구 또는 고액 강제 퇴실 청소비 조항이 있는지 점검하세요.',
            'de': 'Achte auf wiederkehrende Maklergebühren bei Verlängerung oder hohe pauschale Auszugsreinigungskosten.',
        }),
        polite_zh='您好，请问除首年约定中介费外，后续续租和退房是否还有其他服务费或强制保洁费？',
    ),
    LeaseClauseRule(
        id='appliance_inventory_and_repairs',
        number=9,
        titles=MappingProxyType({
            'en': 'Furniture/appliance inventory & normal wear repairs',
            'zh': '家具家电交接清单与自然损耗维修',
            'fr': 'Inventaire mobilier et réparations d’usure normale',
            'ja': '家具家電リストと経年劣化の修理責任',
            'ru': 'Опись мебели/техники и ремонт естественного износа',
            'es': 'Inventario de mobiliario y reparaciones por desgaste',
            'ko': '가구·가전 인수 목록 및 자연 노후 수리 책임',
            'de': 'Inventarliste & Reparaturen bei normalem Verschleiß',
        }),
        presence_pattern=re.compile(r'交接清单|家具|家电|维修|自然损耗'),
        red_flag_pattern=re.compile(r'一切维修(?:费用)?均由乙方承担|甲方概不负责维修|自然老化由租客赔偿'),
        guidance=MappingProxyType({
            'en': 'Normal wear and major appliance/plumbing failures should be the landlord’s repair responsibility.',
            'zh': '家电自然老化与管道线路故障通常应由房东维修，警惕“一切维修均由租客承担”条款，并拍照留存交接清单。',
            'fr': 'L’usure normale et les pannes d’équipements majeurs doivent rester à la charge du bailleur.',
            'ja': '家電や配管の経年劣化は通常大家負担です。「全修理を借主負担」とする条項に注意し入居時に撮影記録しましょう。',
            'ru': 'Естественный износ и поломки крупной техники/труб должен оплачивать хозяин; зафиксируйте опись фото при въезде.',
            'es': 'El desgaste normal y averías principales deben correr por cuenta del propietario; haz fotos del inventario al entrar.',
            'ko': '가전·배관의 자연 노후 수리는 집주인 책임이어야 하므로 ‘모든 수리비 임차인 부담’ 조항을 주의하세요.',
            'de': 'Normaler Verschleiß und größere Geräte-/Rohrschäden gehören zum Vermieter; halte alles per Übergabefotos fest.',
        }),
        polite_zh='您好，我们入住时一起核对家具家电清单，家电正常使用老化损坏由房东负责维修，可以写进合同吗？',
    ),
    LeaseClauseRule(
        id='rent_increase_and_renewal_notice',
        number=10,
        titles=MappingProxyType({
            'en': 'Renewal priority & rent-increase cap',
            'zh': '续租优先权与涨幅上限约定',
            'fr': 'Priorité de renouvellement et plafond de hausse',
            'ja': '更新優先権と家賃値上げ上限',
            'ru': 'Приоритет продления и предел роста аренды',
            'es': 'Prioridad de renovación y tope de subida',
            'ko': '재계약 우선권 및 임대료 인상 상한',
            'de': 'Verlängerungsvorrang & Mieterhöhungs-Deckel',
        }),
        presence_pattern=re.compile(r'续租|优先承租权|涨幅|续约|提前(?:30|60)天'),
        red_flag_pattern=re.compile(r'甲方可任意涨价|无优先续租权|续租涨幅不设上限'),
        guidance=MappingProxyType({
            'en': 'Clarify renewal notice window (e.g., 30 days ahead) and whether rent adjustments have a cap.',
            'zh': '建议约定同等条件下租客享有优先续租权及提前 30 天协商续约，避免到期突击大幅涨租。',
            'fr': 'Précisez un préavis de renouvellement (30 jours) et un éventuel plafond de hausse.',
            'ja': '満了30日前の更新協議や同条件での優先更新権、値上げ上限の有無を事前に明記しましょう。',
            'ru': 'Уточните срок обсуждения продления (за 30 дней) и наличие предела повышения цены.',
            'es': 'Aclara el aviso de renovación (30 días antes) y si existe límite de subida al renovar.',
            'ko': '만기 30일 전 재계약 협의 기한과 동일 조건 우선 재계약권 및 인상 상한을 미리 적어 두세요.',
            'de': 'Kläre eine 30-Tage-Frist für die Verlängerung sowie eine eventuelle Obergrenze für Mietanpassungen.',
        }),
        polite_zh='您好，请问合同到期前 30 天双方协商续租，同等条件下我可以优先续租吗？',
    ),
    LeaseClauseRule(
        id='landlord_default_and_entry_notice',
        number=11,
        titles=MappingProxyType({
            'en': 'Landlord default liability & advance entry notice',
            'zh': '房东违约赔偿与入室提前通知权',
            'fr': 'Responsabilité du bailleur et préavis de visite',
            'ja': '大家違約賠償と立入・内見の事前通知',
            'ru': 'Ответственность хозяина и уведомление о визитах',
            'es': 'Incumplimiento del propietario y aviso previo de visita',
            'ko': '집주인 위약 배상 및 방문·집 보기 사전 통지권',
            'de': 'Vermieter-Haftung & vorherige Besuchsanmeldung',
        }),
        presence_pattern=re.compile(r'甲方违约|提前通知|入室|看房|收回房屋'),
        red_flag_pattern=re.compile(
            r'甲方可随时收回房屋|随时进入房屋|随时(?:进入|入室|上门)?看房|甲方违约不承担赔偿责任|房东单方免责'
        ),
        guidance=MappingProxyType({
            'en': 'Default penalties should be reciprocal, and landlord entry/showings must require prior tenant consent.',
            'zh': '警惕“房东可随时收回/随时看房/随时进门”或单方免责条款，违约责任应对等且入室看房须提前预约同意。',
            'fr': 'Les pénalités doivent être réciproques et toute visite ou entrée doit exiger un accord préalable.',
            'ja': '「いつでも回収・いつでも内見」や片務免責に注意し、違約責任の対等性と事前予約を明記してください。',
            'ru': 'Штрафы должны быть взаимными, а визиты или показы — только по предварительному согласованию.',
            'es': 'Las sanciones deben ser recíprocas y cualquier visita o acceso requiere consentimiento previo.',
            'ko': '‘언제든 회수·수시 집 보기’ 또는 일방적 면책 조항을 주의하고 대등한 배상과 사전 예약을 명시하세요.',
            'de': 'Vertragsstrafen sollten gegenseitig gelten; Besuche oder Besichtigungen bedürfen vorheriger Zustimmung.',
        }),
        polite_zh='您好，请问合同里能否写明违约责任双方对等，且您或中介看房前需提前 24 小时与我预约？',
    ),
    LeaseClauseRule(
        id='fapiao_and_tax_responsibility',
        number=12,
        titles=MappingProxyType({
            'en': 'Rental fapiao (official tax invoice) & tax bearer',
            'zh': '租房发票开具与税费承担',
            'fr': 'Facture fiscale (fapiao) et prise en charge de la taxe',
            'ja': '家賃発票（Fapiao）発行と税負担',
            'ru': 'Официальный счёт-фактура (fapiao) и налог',
            'es': 'Factura fiscal (fapiao) y responsable del impuesto',
            'ko': '임대 공식 영수증(파퍄오) 발행 및 세금 부담',
            'de': 'Miet-Fapiao (Steuerbeleg) & Steuerträger',
        }),
        presence_pattern=re.compile(r'发票|税费|租金发票|fapiao', re.IGNORECASE),
        red_flag_pattern=re.compile(
            r'(?:绝|概|均)?不(?:提供|开具|开)(?:任何)?(?:租房)?发票|不开票|税费按(?:10|15|20)%由乙方承担'
        ),
        guidance=MappingProxyType({
            'en': 'Expats and foreign teachers needing housing-allowance reimbursement must confirm fapiao availability and tax rate upfront.',
            'zh': '外教或外企员工报销房补通常需要合规租房发票，签约前务必写明是否可开票（警惕“不提供发票/不开票”）及税点承担方。',
            'fr': 'Si votre employeur exige un fapiao pour le remboursement, confirmez son émission et le taux fiscal avant de signer.',
            'ja': '住宅手当精算に正規の発票が必要な場合、「発行不可」がないか・税率負担者を契約前に確定させてください。',
            'ru': 'Если работодателю нужен официальный fapiao для компенсации, закрепите выдачу и налоговую ставку до подписания.',
            'es': 'Si necesitas fapiao oficial para el subsidio de vivienda, confirma antes de firmar su emisión y el impuesto.',
            'ko': '주거비 정산용 공식 파퍄오가 필요하다면 계약 전 발행 가능 여부(‘발행 불가’ 주의)와 세율 부담을 확정하세요.',
            'de': 'Wenn du eine offizielle Miet-Fapiao für deinen Arbeitgeber brauchst, kläre Ausstellung und Steuersatz vor Unterschrift.',
        }),
        polite_zh='您好，我公司报销房租需要正规租房发票，请问这套房子是否方便开具发票？相关税点怎么算？',
    ),
)

assert len(LEASE_RED_FLAG_RULES) == 12


def scan_lease_clauses(
    contract_text: str,
    *,
    locale: str = 'en',
    submitted_at: datetime | None = None,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Deterministically scan Chinese lease text against the 12 core red-flag rules (all 8 languages).

    Privacy & compliance invariants:
      - Optional `enforce_switch=True` fails closed when `CJ_LIVING_OS_ENABLED` is off.
      - Fail-closed on empty, non-string, oversized text (>40,000 chars), or invalid/naive `submitted_at`.
      - Detects raw sensitive PII (PRC ID, passport, bank card, mobile, detailed unit address) without
        misclassifying PRC IDs as bank cards, and NEVER echoes raw contract text or detected identifiers.
      - Attests 24-hour ephemeral processing (`stored_in_long_term_memory=False`,
        `eligible_for_model_training=False`, `persisted_raw_contract=False`) and non-legal advice.
    """
    if enforce_switch:
        require_living_os_enabled(env)
    if not isinstance(contract_text, str) or not contract_text.strip():
        raise LivingOSError('lease_text_empty')
    if len(contract_text) > MAX_LEASE_TEXT_CHARS:
        raise LivingOSError('lease_text_too_large')
    if submitted_at is not None:
        if not isinstance(submitted_at, datetime) or submitted_at.tzinfo is None or submitted_at.utcoffset() is None:
            raise LivingOSError('submitted_at_must_be_timezone_aware_datetime')

    now_utc = (submitted_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    expires_at = now_utc + timedelta(hours=EPHEMERAL_LEASE_TTL_HOURS)
    loc = _normalize_locale(locale)

    pii_warning_kinds = detect_lease_pii_categories(contract_text)

    findings: list[dict[str, object]] = []
    red_flag_count = 0
    missing_count = 0

    for rule in LEASE_RED_FLAG_RULES:
        if rule.red_flag_pattern.search(contract_text):
            severity: ClauseSeverity = 'red_flag'
            red_flag_count += 1
        elif rule.presence_pattern.search(contract_text):
            severity = 'present_review'
        else:
            severity = 'missing_verify'
            missing_count += 1

        findings.append({
            'id': rule.id,
            'number': rule.number,
            'title': rule.titles[loc],
            'severity': severity,
            'guidance': rule.guidance[loc],
            'polite_chinese_script': rule.polite_zh,
        })

    return {
        'locale': loc,
        'clause_count': len(LEASE_RED_FLAG_RULES),
        'red_flag_count': red_flag_count,
        'missing_clause_count': missing_count,
        'findings': findings,
        'pii_redaction_warning': bool(pii_warning_kinds),
        'detected_pii_categories': pii_warning_kinds,
        'ephemeral_ttl_hours': EPHEMERAL_LEASE_TTL_HOURS,
        'expires_at': expires_at.isoformat(),
        'stored_in_long_term_memory': False,
        'eligible_for_model_training': False,
        'persisted_raw_contract': False,
        'is_legal_advice': False,
        'disclaimer': LEASE_NON_LEGAL_DISCLAIMER_I18N[loc],
    }


# ---------------------------------------------------------------------------
# 4. G2C Living Subscriptions (Standard $6.99/$49.99 & Expat Pro $12.99/$99.99)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LivingPlanDefinition:
    plan_id: str
    tier: LivingPlanTier
    billing_cycle: LivingBillingCycle
    price_usd_cents: int
    currency: str
    duration_days: int
    apple_iap_product_id: str
    web_sku: str
    lease_scans_per_year: int | None  # None = unlimited
    concierge_calls_per_month: int
    titles: Mapping[str, str]


LIVING_SUBSCRIPTION_PLANS: Mapping[str, LivingPlanDefinition] = MappingProxyType({
    'living_standard_monthly': LivingPlanDefinition(
        plan_id='living_standard_monthly',
        tier='standard',
        billing_cycle='monthly',
        price_usd_cents=699,
        currency='USD',
        duration_days=30,
        apple_iap_product_id='space.go2china.living.standard.monthly',
        web_sku='g2c_living_standard_monthly',
        lease_scans_per_year=3,
        concierge_calls_per_month=0,
        titles=MappingProxyType({
            'en': 'G2C Living Standard (Monthly)',
            'zh': 'G2C Living 标准版（月付）',
            'fr': 'G2C Living Standard (Mensuel)',
            'ja': 'G2C Living スタンダード（月額）',
            'ru': 'G2C Living Стандарт (Месяц)',
            'es': 'G2C Living Estándar (Mensual)',
            'ko': 'G2C Living 스탠다드 (월간)',
            'de': 'G2C Living Standard (Monatlich)',
        }),
    ),
    'living_standard_annual': LivingPlanDefinition(
        plan_id='living_standard_annual',
        tier='standard',
        billing_cycle='annual',
        price_usd_cents=4999,
        currency='USD',
        duration_days=365,
        apple_iap_product_id='space.go2china.living.standard.annual',
        web_sku='g2c_living_standard_annual',
        lease_scans_per_year=3,
        concierge_calls_per_month=0,
        titles=MappingProxyType({
            'en': 'G2C Living Standard (Annual)',
            'zh': 'G2C Living 标准版（年付）',
            'fr': 'G2C Living Standard (Annuel)',
            'ja': 'G2C Living スタンダード（年額）',
            'ru': 'G2C Living Стандарт (Год)',
            'es': 'G2C Living Estándar (Anual)',
            'ko': 'G2C Living 스탠다드 (연간)',
            'de': 'G2C Living Standard (Jährlich)',
        }),
    ),
    'living_expat_pro_monthly': LivingPlanDefinition(
        plan_id='living_expat_pro_monthly',
        tier='expat_pro',
        billing_cycle='monthly',
        price_usd_cents=1299,
        currency='USD',
        duration_days=30,
        apple_iap_product_id='space.go2china.living.expat_pro.monthly',
        web_sku='g2c_living_expat_pro_monthly',
        lease_scans_per_year=None,
        concierge_calls_per_month=2,
        titles=MappingProxyType({
            'en': 'G2C Living Expat Pro (Monthly)',
            'zh': 'G2C Living Expat Pro 安家版（月付）',
            'fr': 'G2C Living Expat Pro (Mensuel)',
            'ja': 'G2C Living Expat Pro（月額）',
            'ru': 'G2C Living Expat Pro (Месяц)',
            'es': 'G2C Living Expat Pro (Mensual)',
            'ko': 'G2C Living Expat Pro (월간)',
            'de': 'G2C Living Expat Pro (Monatlich)',
        }),
    ),
    'living_expat_pro_annual': LivingPlanDefinition(
        plan_id='living_expat_pro_annual',
        tier='expat_pro',
        billing_cycle='annual',
        price_usd_cents=9999,
        currency='USD',
        duration_days=365,
        apple_iap_product_id='space.go2china.living.expat_pro.annual',
        web_sku='g2c_living_expat_pro_annual',
        lease_scans_per_year=None,
        concierge_calls_per_month=2,
        titles=MappingProxyType({
            'en': 'G2C Living Expat Pro (Annual)',
            'zh': 'G2C Living Expat Pro 安家版（年付）',
            'fr': 'G2C Living Expat Pro (Annuel)',
            'ja': 'G2C Living Expat Pro（年額）',
            'ru': 'G2C Living Expat Pro (Год)',
            'es': 'G2C Living Expat Pro (Anual)',
            'ko': 'G2C Living Expat Pro (연간)',
            'de': 'G2C Living Expat Pro (Jährlich)',
        }),
    ),
})


def quote_living_subscription(
    plan_id: str,
    *,
    source_channel: LivingSourceChannel,
    legal_entity: LivingLegalEntity | None = None,
    locale: str = 'en',
    env: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Return a fail-closed subscription quote enforcing Apple 3.1.1 / 3.1.3 channel isolation."""
    require_living_subscription_sales_enabled(env)

    plan = LIVING_SUBSCRIPTION_PLANS.get(plan_id)
    if plan is None:
        raise LivingOSError(f'unknown_living_plan: {plan_id!r}')
    if source_channel not in ('apple_iap', 'web_checkout'):
        raise LivingOSError(f'invalid_source_channel: {source_channel!r}')

    if source_channel == 'apple_iap':
        entity: LivingLegalEntity = legal_entity or 'CN_GZ'
        if entity != 'CN_GZ':
            raise LivingComplianceError('apple_iap_requires_cn_gz_entity')
        ledger_domain: LivingLedgerDomain = 'apple_iap_living'
        sku_field = plan.apple_iap_product_id
    else:
        entity = legal_entity or 'HK'
        if entity not in ('HK', 'US_NM'):
            raise LivingComplianceError('web_checkout_requires_hk_or_us_nm_entity')
        ledger_domain = 'web_living'
        sku_field = plan.web_sku

    loc = _normalize_locale(locale)
    title = plan.titles[loc]
    if source_channel == 'apple_iap':
        assert_no_ios_living_steering('ios_native', title)

    payload: dict[str, Any] = {
        'plan_id': plan.plan_id,
        'tier': plan.tier,
        'billing_cycle': plan.billing_cycle,
        'title': title,
        'price_usd_cents': plan.price_usd_cents,
        'price_display_usd': f'${plan.price_usd_cents / 100:.2f}',
        'currency': plan.currency,
        'duration_days': plan.duration_days,
        'source_channel': source_channel,
        'legal_entity': entity,
        'ledger_domain': ledger_domain,
        'sku': sku_field,
        'lease_scans_per_year': plan.lease_scans_per_year,
        'concierge_calls_per_month': plan.concierge_calls_per_month,
        'honest_compliance_notice': DIGITAL_NOMAD_HONEST_NOTICE_I18N[loc],
        'non_legal_disclaimer': LEASE_NON_LEGAL_DISCLAIMER_I18N[loc],
        'privacy_attestation': dict(LIVING_PRIVACY_ATTESTATION),
    }
    return payload
