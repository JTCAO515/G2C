"""Build 112-B (#B04 G2C Living): Long-term China Living OS backend rules, onboarding & subscriptions.

Provides fail-closed backend capabilities for expats, international students, foreign teachers,
and long-stay residents across 8 Chinese cities (Beijing, Shanghai, Guangzhou, Shenzhen, Chengdu,
Hangzhou, Dali, Sanya):
  1. **Fail-Closed Feature Switch**:
     - `CJ_LIVING_OS_ENABLED` defaults strictly to `'off'`. Invalid values fail closed.
     - Commercial subscription quotes additionally require `CJ_COMMERCE_ENABLED=on` and
       `CJ_COMMERCE_NEW_SALES_PAUSED != on`.
  2. **8-City 30-Day Newcomer Onboarding Checklists**:
     - Covers 24h local police accommodation registration (with pure-Chinese landlord collaboration
       card), real-name SIM card MRZ exact-name guard, expat-friendly bank branch directory notes,
       and Alipay/WeChat Pay high-limit verification.
  3. **12-Clause Chinese Lease Contract Red-Flag Scanner Rules**:
     - Deterministic structured scanning across 12 critical rental-contract fields (rent, deposit,
       payment cycle, utilities/management fee, early termination, police registration cooperation,
       ownership/sublease proof, agency/hidden fees, appliance inventory/repairs, rent increase,
       landlord default/entry notice, fapiao/tax).
     - Enforces mandatory non-legal-advice disclaimer + ephemeral 24-hour burn-after-reading TTL
       (`stored_in_long_term_memory=False`, `eligible_for_model_training=False`, zero raw contract
       persistence, PII leak screening).
  4. **G2C Living Subscription Plans (Fail-Closed Default OFF, Apple 3.1.1 / 3.1.3 Isolated)**:
     - Standard: `$6.99/month` (699 cents) or `$49.99/year` (4999 cents)
     - Expat Pro: `$12.99/month` (1299 cents) or `$99.99/year` (9999 cents)
     - `apple_iap` channel (`CN_GZ`) never carries web-checkout steering links or wording.
     - `web_checkout` channel (`HK` / `US_NM`) syncs read-only entitlements (Apple 3.1.3(b)).
  5. **Honest Compliance Disclosures (all 8 languages)**:
     - Explicitly states China has no dedicated digital nomad visa and 30-day visa-free stays
       cannot engage in local Mainland China employment.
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
# 1. Honest Compliance & Privacy Attestations (all 8 languages)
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

# Reject direct personal identifiers accidentally pasted into lease text before storing/echoing.
_CN_ID_RE = re.compile(r'(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Za-z])')
_BANK_CARD_RE = re.compile(r'(?<!\d)(?:\d[ -]?){16,19}(?!\d)')
_PASSPORT_LABEL_RE = re.compile(r'(?:护照号|passport\s*(?:no|number|#))\s*[:：]?\s*[A-Z0-9]{6,12}', re.IGNORECASE)


def assert_no_ios_living_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1: iOS native Living flows must never steer digital subscriptions to Web."""
    if surface != 'ios_native':
        return
    lowered = text_or_url.lower()
    for term in IOS_LIVING_STEERING_TERMS:
        if term in lowered:
            raise LivingComplianceError(f'apple_3_1_1_steering_prohibited: {term!r}')


# ---------------------------------------------------------------------------
# 2. 8-City 30-Day Newcomer Onboarding Catalog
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
    '房东您好，根据中国出入境管理规定，外籍住户入住后须在 24 小时内办理《临时住宿登记表》。'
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'At China Mobile / China Unicom flagship halls (Sanlitun, Wudaokou), verify your English name matches the passport MRZ spacing and order character-for-character.',
            'zh': '前往三里屯或五道口三大运营商营业厅办实名卡，务必核对英文姓名顺序与空格同护照 MRZ 机读码完全一致，避免后续银行开户风控拦截。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou, and CMB Liangmaqiao. Bring passport, police registration slip, and Z/X permit.',
            'zh': '涉外友好网点：中国银行朝阳/三里屯支行、工商银行海淀五道口支行、招商银行亮马桥支行；带齐护照、住宿登记表与工作/学习证明。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Link your new China UnionPay debit card in Alipay and WeChat Pay to unlock rent, heating, and utility bill payments above foreign-card limits.',
            'zh': '开户后在支付宝与微信绑定境内银联储蓄卡并完成护照实名升级，解除外卡单笔及年度房租/水电缴费额度限制。',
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Confirm your surname/given-name order at Jing’an, Xuhui, or Lujiazui carrier stores matches your passport MRZ exactly before leaving the counter.',
            'zh': '在静安、徐汇或陆家嘴运营商直营厅实名开卡，离柜前核对系统录入英文名与护照 MRZ 字符顺序及空格零偏差。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Jing’an / Former French Concession, ICBC Lujiazui, HSBC Shanghai IFC, and CMB Xuhui.',
            'zh': '涉外友好网点：中国银行静安/淮海中路支行、工商银行陆家嘴支行、汇丰上海国金中心网点、招商银行徐汇支行。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Complete real-name upgrade with passport + China debit card in Alipay/WeChat to pay monthly rent, State Grid electricity, and fiber broadband.',
            'zh': '使用护照与境内储蓄卡升级支付宝/微信实名认证，顺畅支付月租、国网电费与宽带费用。',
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Use Tianhe Zhujiang New Town or Yuexiu main carrier halls and double-check MRZ exact spelling and spaces so bank transfers do not lock.',
            'zh': '建议前往珠江新城或越秀运营商旗舰营业厅办理实名卡，确保英文全名与护照 MRZ 一字不差，防止银行卡风控锁死。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center, and CMB Pazhou / Tianhe.',
            'zh': '涉外友好网点：中国银行珠江新城支行、工商银行天河体育中心支行、招商银行天河/琶洲支行。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Upgrade Alipay & WeChat Pay with your local bank card for rent, Canton metro/bus passes, and utility auto-pay.',
            'zh': '绑定广州本地银联卡完成支付宝/微信大额认证，便捷缴纳房租、水电燃气与羊城通交通费。',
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'At Futian CBD, Nanshan Shekou, or High-Tech Park carrier stores, verify MRZ uppercase spacing matches your passport before activating banking SMS.',
            'zh': '前往福田中心区、南山蛇口或科技园主营业厅实名开卡，确认姓名大小写与空格与护照 MRZ 完全一致。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Shekou / Sea World, CMB Headquarters Futian, ICBC Nanshan High-Tech Park.',
            'zh': '涉外友好网点：中国银行蛇口/海上世界支行、招商银行福田总行营业部、工商银行南山科技园支行。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Bind your mainland debit card to Alipay/WeChat for high-limit rent transfers and cross-border HK-SZ commuter expenses.',
            'zh': '绑定境内储蓄卡完成支付宝与微信大额认证，覆盖房租转账及深港通勤日常大额消费。',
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Visit Chunxi Road or Gaoxin Tianfu carrier flagship stores and verify MRZ full name consistency (watch out for middle-name truncation).',
            'zh': '前往春熙路或高新天府运营商主厅办实名卡，特别注意中间名不可随意截断，须与护照 MRZ 字符完全一致。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Sichuan Branch (Wuhou/Tongzilin), ICBC Chunxi Road, CMB Gaoxin Financial City.',
            'zh': '涉外友好网点：中国银行武侯/桐梓林支行、工商银行春熙路支行、招商银行高新金融城支行。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Verify Alipay & WeChat Pay with passport + local UnionPay card for quarterly rent payments and utility top-ups.',
            'zh': '绑定本地银联卡完成支付宝/微信实名大额认证，支持押一付三房租与水电气充值。',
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'At West Lake, Binjiang, or Future Sci-Tech City flagship halls, match passport MRZ spelling and spacing 100%.',
            'zh': '前往西湖、滨江或未来科技城运营商直营厅开卡，务必确保英文姓名拼写及空格与护照 MRZ 100% 一致。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China West Lake / Xihu, ICBC Binjiang, CMB Qianjiang New City.',
            'zh': '涉外友好网点：中国银行西湖支行、工商银行滨江支行、招商银行钱江新城支行。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Link your Hangzhou UnionPay card to Alipay/WeChat for rent, smart electricity meters, and Zhejiang public transit.',
            'zh': '完成支付宝与微信大额认证并绑定本地储蓄卡，便捷缴纳房租、智能电表充值与公共交通费用。',
        }),
        short_stay_work_warning=False,
    ),
    'dali': CityOnboardingProfile(
        city='dali',
        adcode='532900',
        names=MappingProxyType({
            'en': 'Dali', 'zh': '大理', 'fr': 'Dali', 'ja': '大理',
            'ru': 'Дали', 'es': 'Dali', 'ko': '다리', 'de': 'Dali',
        }),
        police_registration_note=MappingProxyType({
            'en': 'Register within 24h at Dali Ancient Town or Xiaguan local Paichusuo if staying in a private rental or guesthouse without automated hotel reporting.',
            'zh': '若入住民宿或私人长租院落（非自动联网酒店），须于 24 小时内携房东材料前往大理古城或下关辖区派出所办理登记。',
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Use Xiaguan or Dali Ancient Town official China Mobile / China Unicom business halls and double-check MRZ exact name entry.',
            'zh': '前往下关或大理古城运营商直营主营业厅办理实名卡，核对护照 MRZ 英文姓名零偏差。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Dali Prefecture Main Branch (Xiaguan) and ICBC Xiaguan Main Branch. Note: short-stay visa-free visitors usually cannot open full local payroll accounts.',
            'zh': '涉外友好网点：中国银行大理州分行（下关）、工商银行下关主营业部；提示：30 天免签短期旅居者通常无法开立工资结算类账户。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Verify passport identity in Alipay/WeChat early for monthly courtyard stays, café co-working passes, and utility bills. Remember: 30-day visa-free entry does not allow local China employment.',
            'zh': '提前完成护照实名认证便于支付大理院落住宿与日常开销；切记中国无专门数字游民签证，30 天免签不可从事境内受雇工作。',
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
        }),
        sim_mrz_note=MappingProxyType({
            'en': 'Visit Jiyang / Tianya main carrier halls in downtown Sanya and verify your English name matches the passport MRZ character-for-character.',
            'zh': '前往三亚市区吉阳/天涯主营业厅办实名卡，确认英文姓名拼写及空格与护照 MRZ 完全一致。',
        }),
        bank_branches_note=MappingProxyType({
            'en': 'Expat-ready branches: Bank of China Sanya Main Branch (Jiefang Rd) and ICBC Sanya Main Branch. Hainan FTP work/residence permit holders bring full permit packets.',
            'zh': '涉外友好网点：中国银行三亚分行（解放路）、工商银行三亚主营业部；海南自贸港工作/居留许可持有人请携全套证明办理。',
        }),
        payment_limit_note=MappingProxyType({
            'en': 'Complete Alipay/WeChat passport verification for apartment utilities and coastal living. Remember: Hainan visa-free stays prohibit local employment without a Z work permit.',
            'zh': '完成支付宝与微信实名升级便于日常水电与物业缴费；切记海南免签停留同样不可未经许可从事境内受雇工作。',
        }),
        short_stay_work_warning=True,
    ),
})


def get_city_onboarding_checklist(city: str, *, locale: str = 'en') -> dict[str, object]:
    """Return the structured 30-day newcomer onboarding checklist for one of the 8 Living cities."""
    if not isinstance(city, str):
        raise LivingOSError('city_invalid')
    slug = city.strip().lower()
    profile = CITY_ONBOARDING_PROFILES.get(slug)
    if profile is None:
        raise LivingOSError(f'unsupported_living_city: {city!r}')
    loc = _normalize_locale(locale)
    note_lang = 'zh' if loc == 'zh' else 'en'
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
                'detail': profile.police_registration_note[note_lang],
                'landlord_brightface_zh': LANDLORD_POLICE_REGISTRATION_CARD_ZH,
            },
            {
                'id': f'{profile.city}.sim-mrz-match',
                'order': 2,
                'category': 'sim_mrz',
                'detail': profile.sim_mrz_note[note_lang],
            },
            {
                'id': f'{profile.city}.expat-bank-branch',
                'order': 3,
                'category': 'bank_account',
                'detail': profile.bank_branches_note[note_lang],
            },
            {
                'id': f'{profile.city}.payment-high-limit',
                'order': 4,
                'category': 'payment_limit',
                'detail': profile.payment_limit_note[note_lang],
            },
        ],
        'short_stay_work_warning': profile.short_stay_work_warning,
        'honest_compliance_notice': DIGITAL_NOMAD_HONEST_NOTICE_I18N[loc],
        'privacy_attestation': dict(LIVING_PRIVACY_ATTESTATION),
    }


# ---------------------------------------------------------------------------
# 3. 12-Clause Chinese Lease Contract Red-Flag Scanner Rules (Ephemeral 24h)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LeaseClauseRule:
    id: str
    number: int
    title_en: str
    title_zh: str
    presence_pattern: re.Pattern[str]
    red_flag_pattern: re.Pattern[str]
    red_flag_reason_en: str
    red_flag_reason_zh: str
    polite_zh: str


LEASE_RED_FLAG_RULES: tuple[LeaseClauseRule, ...] = (
    LeaseClauseRule(
        id='monthly_rent_and_currency',
        number=1,
        title_en='Monthly rent, currency & tax inclusion',
        title_zh='月租金、币种与含税说明',
        presence_pattern=re.compile(r'月租金|房租|租金为|人民币|RMB|CNY', re.IGNORECASE),
        red_flag_pattern=re.compile(r'租金(?:随时|单方)调整|口头约定租金|不含任何费用明细'),
        red_flag_reason_en='Rent amount should be fixed in RMB for the full lease term without unilateral mid-lease hikes.',
        red_flag_reason_zh='合同中疑似允许单方调整租金或金额不明，应明确租期内固定人民币月租金。',
        polite_zh='房东您好，请问合同里的月租金（人民币）在租期内是否固定不变？方便把具体金额写清楚吗？',
    ),
    LeaseClauseRule(
        id='deposit_ratio_and_refund',
        number=2,
        title_en='Deposit ratio & refund timeline',
        title_zh='押金比例与退租退还时限',
        presence_pattern=re.compile(r'押金|保证金|押一|押二'),
        red_flag_pattern=re.compile(r'押金(?:概)?不退还|没收全部押金|押三|押四|退租后(?:30|60|90)天以上退还|无条件扣除押金'),
        red_flag_reason_en='Standard deposit is 1 month (occasionally 2). Reject blanket forfeiture or vague refund timelines.',
        red_flag_reason_zh='常规为押一（少数押二），警惕“概不退还”“没收全部押金”或退还时限过长条款，建议写明退房验收后 3–7 个工作日退还。',
        polite_zh='房东您好，请问退租验收无损坏后，押金能否写明在 7 个工作日内退回给我？',
    ),
    LeaseClauseRule(
        id='payment_cycle',
        number=3,
        title_en='Payment cycle (Pay-3 / Pay-1) & late fee cap',
        title_zh='付款周期（押一付三/付一）与逾期上限',
        presence_pattern=re.compile(r'付三|付一|付二|付六|按季|按月|支付周期|交租日'),
        red_flag_pattern=re.compile(r'年付|一次性付清全年|逾期(?:每日|每天)(?:收取)?(?:[1-9]\d|[2-9])%|逾期1天即解除合同'),
        red_flag_reason_en='Check whether upfront Pay-6/annual payment or excessive daily late penalties (>0.1%/day) appear.',
        red_flag_reason_zh='注意是否要求年付/半年付或设定过高日违约金，建议明确合理宽限期（如 3–5 天）与合理违约金比例。',
        polite_zh='房东您好，请问租金能否改为押一付三或按月支付，并写明 3 至 5 天付款宽限期？',
    ),
    LeaseClauseRule(
        id='property_management_and_utilities',
        number=4,
        title_en='Property management fee, heating & utility rates',
        title_zh='物业费、取暖费与民水民电标准',
        presence_pattern=re.compile(r'物业费|水费|电费|燃气|取暖费|暖气|宽带'),
        red_flag_pattern=re.compile(r'商水商电|商业水电|全部由乙方承担物业费和取暖费|水电按房东指定价格'),
        red_flag_reason_en='Confirm whether utilities are residential or expensive commercial rates, and who pays management/heating fees.',
        red_flag_reason_zh='警惕商水商电或高价代收水电，并核对物业费与北方取暖费由房东还是租客承担。',
        polite_zh='房东您好，请问这套房是民水民电吗？物业费和取暖费由哪一方承担，方便写进合同里吗？',
    ),
    LeaseClauseRule(
        id='early_termination_penalty',
        number=5,
        title_en='Early termination penalty & sublease option',
        title_zh='提前退租罚则与转租条款',
        presence_pattern=re.compile(r'提前退租|提前解除|解约|转租|违约金'),
        red_flag_pattern=re.compile(r'支付剩余全部租金|扣除(?:两|2|三|3)个月租金作为违约金|严禁转租且不退任何费用'),
        red_flag_reason_en='Watch out for penalties demanding all remaining rent; negotiate mutual 30-day notice or landlord-approved subletting.',
        red_flag_reason_zh='警惕“提前退租需赔付剩余全部租金”霸王条款，建议约定提前 30 天通知或经房东同意可协助转租。',
        polite_zh='房东您好，如果因工作变动需提前退租，提前 30 天通知并协助找到新租客，能否按约定退还押金？',
    ),
    LeaseClauseRule(
        id='police_registration_cooperation',
        number=6,
        title_en='Written landlord cooperation for 24h police registration',
        title_zh='房东配合办理 24h 派出所住宿登记',
        presence_pattern=re.compile(r'住宿登记|派出所|境外人员|外籍登记|居住登记'),
        red_flag_pattern=re.compile(r'不配合(?:办理)?(?:住宿)?登记|拒不提供房产证|自行解决派出所登记|不得办理外籍登记'),
        red_flag_reason_en='Foreign residents must register within 24 hours; never sign a lease where the landlord refuses registration documents.',
        red_flag_reason_zh='外籍租客依法须 24 小时内办派出所登记，凡写明“不配合登记/不提供房产证复印件”均属高风险红旗条款。',
        polite_zh='房东您好，我需要依法办理 24 小时派出所临时住宿登记，方便在合同里写明您配合提供相关材料吗？',
    ),
    LeaseClauseRule(
        id='ownership_and_sublease_verification',
        number=7,
        title_en='Property ownership deed & sub-landlord authorization',
        title_zh='房屋权属证明与二房东授权核验',
        presence_pattern=re.compile(r'房产证|不动产权证|产权人|委托书|转租授权'),
        red_flag_pattern=re.compile(r'二房东无授权|无法提供产权证|口头授权转租|不提供房产证'),
        red_flag_reason_en='Always verify the landlord’s property deed or written owner authorization if renting from a sub-landlord.',
        red_flag_reason_zh='签约前须核验不动产权证或原房东书面转租授权书，防范无权二房东跑路风险。',
        polite_zh='房东您好，为了双方安心，签约前方便看一下不动产权证或房主书面委托授权书吗？',
    ),
    LeaseClauseRule(
        id='agency_fee_and_hidden_charges',
        number=8,
        title_en='Agency commission & hidden service/cleaning fees',
        title_zh='中介费归属与隐藏服务/保洁费',
        presence_pattern=re.compile(r'中介费|佣金|居间服务费|服务费|保洁费'),
        red_flag_pattern=re.compile(r'退租强制收取高额保洁费|每年重复收取中介费|额外管理服务费|卫生折旧费'),
        red_flag_reason_en='Check for recurring annual agency fees or mandatory non-itemized move-out cleaning charges.',
        red_flag_reason_zh='警惕续租仍重复收中介费、强制高额退房保洁费或名目不明的管理服务费。',
        polite_zh='请问除首年约定中介费外，后续续租和退房是否还有其他服务费或强制保洁费？',
    ),
    LeaseClauseRule(
        id='appliance_inventory_and_repairs',
        number=9,
        title_en='Furniture/appliance inventory & normal wear repairs',
        title_zh='家具家电交接清单与自然损耗维修',
        presence_pattern=re.compile(r'交接清单|家具|家电|维修|自然损耗'),
        red_flag_pattern=re.compile(r'一切维修(?:费用)?均由乙方承担|甲方概不负责维修|自然老化由租客赔偿'),
        red_flag_reason_en='Normal wear and major appliance/plumbing failures should be the landlord’s repair responsibility.',
        red_flag_reason_zh='家电自然老化与管道线路故障通常应由房东维修，警惕“一切维修均由租客承担”条款，并拍照留存交接清单。',
        polite_zh='房东您好，我们入住时一起核对家具家电清单，家电正常使用老化损坏由房东负责维修，可以写进合同吗？',
    ),
    LeaseClauseRule(
        id='rent_increase_and_renewal_notice',
        number=10,
        title_en='Renewal priority & rent-increase cap',
        title_zh='续租优先权与涨幅上限约定',
        presence_pattern=re.compile(r'续租|优先承租权|涨幅|续约|提前(?:30|60)天'),
        red_flag_pattern=re.compile(r'甲方可任意涨价|无优先续租权|续租涨幅不设上限'),
        red_flag_reason_en='Clarify renewal notice window (e.g., 30 days ahead) and whether rent adjustments have a cap.',
        red_flag_reason_zh='建议约定同等条件下租客享有优先续租权及提前 30 天协商续约，避免到期突击大幅涨租。',
        polite_zh='房东您好，请问合同到期前 30 天双方协商续租，同等条件下我可以优先续租吗？',
    ),
    LeaseClauseRule(
        id='landlord_default_and_entry_notice',
        number=11,
        title_en='Landlord default liability & advance entry notice',
        title_zh='房东违约赔偿与入室提前通知权',
        presence_pattern=re.compile(r'甲方违约|提前通知|入室|看房|收回房屋'),
        red_flag_pattern=re.compile(r'甲方可随时收回房屋|随时进入房屋|甲方违约不承担赔偿责任|房东单方免责'),
        red_flag_reason_en='Default penalties should be reciprocal, and landlord entry/showings must require prior tenant consent.',
        red_flag_reason_zh='警惕“房东可随时收回/随时进门”或单方免责条款，违约责任应对等且入室看房须提前预约同意。',
        polite_zh='房东您好，请问合同里能否写明违约责任双方对等，且您或中介看房前需提前 24 小时与我预约？',
    ),
    LeaseClauseRule(
        id='fapiao_and_tax_responsibility',
        number=12,
        title_en='Rental fapiao (official tax invoice) & tax bearer',
        title_zh='租房发票开具与税费承担',
        presence_pattern=re.compile(r'发票|税费|租金发票|fapiao', re.IGNORECASE),
        red_flag_pattern=re.compile(r'绝不开具发票|不开任何发票|税费按(?:10|15|20)%由乙方承担'),
        red_flag_reason_en='Expats and foreign teachers needing housing-allowance reimbursement must confirm fapiao availability and tax rate upfront.',
        red_flag_reason_zh='外教或外企员工报销房补通常需要合规租房发票，签约前务必写明是否可开票及开票税点承担方。',
        polite_zh='房东您好，我公司报销房租需要正规租房发票，请问这套房子是否方便开具发票？相关税点怎么算？',
    ),
)

assert len(LEASE_RED_FLAG_RULES) == 12


def scan_lease_clauses(
    contract_text: str,
    *,
    locale: str = 'en',
    submitted_at: datetime | None = None,
) -> dict[str, object]:
    """Deterministically scan Chinese lease text against the 12 core red-flag rules.

    Privacy & compliance invariants:
      - Fail-closed on empty, non-string, or oversized text (>40,000 chars).
      - Detects raw sensitive PII (18-digit PRC ID, bank card PAN, labeled passport number) and
        NEVER echoes raw contract text or detected identifiers back in the result.
      - Attests 24-hour ephemeral processing (`stored_in_long_term_memory=False`,
        `eligible_for_model_training=False`, `persisted_raw_contract=False`) and non-legal advice.
    """
    if not isinstance(contract_text, str) or not contract_text.strip():
        raise LivingOSError('lease_text_empty')
    if len(contract_text) > MAX_LEASE_TEXT_CHARS:
        raise LivingOSError('lease_text_too_large')
    if submitted_at is not None and (submitted_at.tzinfo is None or submitted_at.utcoffset() is None):
        raise LivingOSError('submitted_at_must_be_timezone_aware')

    now_utc = (submitted_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    expires_at = now_utc + timedelta(hours=EPHEMERAL_LEASE_TTL_HOURS)
    loc = _normalize_locale(locale)
    use_zh = loc == 'zh'

    pii_warning_kinds: list[str] = []
    if _CN_ID_RE.search(contract_text):
        pii_warning_kinds.append('prc_id_number')
    if _BANK_CARD_RE.search(contract_text):
        pii_warning_kinds.append('bank_card_number')
    if _PASSPORT_LABEL_RE.search(contract_text):
        pii_warning_kinds.append('passport_number')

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
            'title': rule.title_zh if use_zh else rule.title_en,
            'severity': severity,
            'guidance': rule.red_flag_reason_zh if use_zh else rule.red_flag_reason_en,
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
