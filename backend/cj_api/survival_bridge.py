"""Build 113-D (#2969): Super-App Survival Bridge, AI Lens Trio & $9.99 Concur/Expensify Expense Pack.

Pure local / offline-first backend logic with zero new external paid APIs:
  1. **Fail-Closed Feature Switches** (all default strictly to `'off'`, invalid values fail closed):
     - `CJ_SURVIVAL_BRIDGE_ENABLED`
     - `CJ_AI_LENS_TRIO_ENABLED`
     - `CJ_COMMERCE_EXPENSE_PACK_ENABLED` (plus `CJ_COMMERCE_ENABLED=on` and not paused)
  2. **Apple 3.1.1 Anti-Steering (`assert_no_ios_steering`)**:
     - Normalizes NFKC + zero-width/Cf + whitespace across `ios`, `ios_native`, `ios_app`, `storekit`,
       `app_store`, `appstore`, `apple_iap`, `ipados`, `iphoneos`.
     - Zero unconfigured StoreKit SKU or hardcoded Web price on iOS catalog; scans trip title AND all
       expense entry fields (`merchant_en`, `merchant_zh`, `city`, `memo`, `fx_reference_note`, `receipt_ref`).
  3. **Super-App Survival Bridge (8 Languages, Zero Fallback)**:
     - WeChat / Alipay table-QR ordering screenshot glossary (`堂食`, `外带`, `免辣`, `少冰`, `下单`, `结账`, etc.)
       with NFKC + Cf-stripped deterministic local OCR matching.
     - 8-language -> pure Simplified Chinese BrightFace allergen & dietary ordering card enforcing
       exact single thank-you (`谢谢` count == 1) and mandatory cross-contamination disclaimer.
  4. **AI Lens Trio Offline Structured Analysis Contract & Safety Guards**:
     - Mode 1 (`menu_ingredients`): NFKC + Cf-stripped China GB 7718 priority allergen + hidden-sauce
       highlighter with mandatory cross-contamination disclaimer (`allergen_guarantee=False`).
     - Mode 2 (`otc_packaging`): ADR-0018 §2.4 pharmacist-gated OTC packaging scanner. In default unverified
       mode (`verified_medication_record=None`, strictly fail-closed), extracts ONLY non-clinical physical
       packaging marks (OTC red/green badge, NMPA `国药准字` approval code, manufacture date/batch/expiry,
       physical box route mark `外用`/`口服`) — NEVER outputs unverified bilingual drug/ingredient mappings or
       `printed_indications` — and mandatorily attaches both the physical-marks-only warning and a pure
       Simplified Chinese pharmacist BrightFace ShowCard (`您好，请问这种药的成分、适用人群和注意事项是什么？谢谢！`).
       Bilingual medication details are exposed ONLY when an explicitly pharmacist-verified
       `MedicationRecord` (`review_status == 'verified'`) or `VerifiedMedicationView` is supplied.
     - Mode 3 (`trade_bargain_anchor`): Legitimate specialty & trade reference price bands + polite
       bargaining ShowCard (single thank-you == 1), strictly rejecting counterfeit / replica / fake-market
       queries AND guide commission / kickback / rebate steering.
  5. **$9.99 English Business Travel Expense Pack Encapsulation (SAP Concur & Expensify)**:
     - Wraps `commerce/receipts/expense_export.py` with e-fapiao (`数电票`) / regular fapiao (`普通发票`) /
       non-tax category tagging, reference FX / original-currency notes, strict zero PII (PRC ID, passport,
       bank card/BIN, phone, email, WeChat ID, room number), OWASP CSV formula injection (`=`, `+`, `-`, `@`,
       `\\t`, `\\r`, `\\n`, `Cf`, `Cc`, `\\u2028`, `\\u2029`) neutralization, and Apple 3.1.1 channel isolation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import os
import re
from types import MappingProxyType
from typing import Any, Literal, Mapping, Sequence

from cj_fact.policy import FactFailure
from cj_fact.sourcing import assert_no_counterfeit_content

from .commerce.orders.pii_guard import SensitiveDataError, assert_no_sensitive_data
from .commerce.pharmacy.bilingual_meds import (
    MedicalRedlineError,
    MedicationNotVerifiedError,
    MedicationRecord,
    VerifiedMedicationView,
    assert_medication_verified,
    assert_no_medical_redline,
    gate_verified_medication,
)
from .commerce.receipts.expense_export import (
    EXPENSE_PACK_NON_TAX_DISCLAIMER_EN,
    EXPENSE_PACK_PRICE_USD_MINOR,
    EXPENSE_PACK_SKU,
    INVOICE_CATEGORIES,
    SWITCH_EXPENSE_PACK_ENABLED,
    BusinessExpensePack,
    ExpenseReceiptError,
    InvoiceCategory,
    WalletExpenseEntry,
    _strip_exempt_tokens,
    find_extended_pii_reason,
    generate_business_expense_pack,
    is_expense_pack_enabled,
    normalize_for_security_scan,
)

# ---------------------------------------------------------------------------
# Constants & Fail-Closed Switches (default strictly 'off')
# ---------------------------------------------------------------------------

SWITCH_SURVIVAL_BRIDGE_ENABLED = 'CJ_SURVIVAL_BRIDGE_ENABLED'
SWITCH_AI_LENS_TRIO_ENABLED = 'CJ_AI_LENS_TRIO_ENABLED'
_MODES_OFF_ON = frozenset(('off', 'on'))

SUPPORTED_SURVIVAL_LOCALES: tuple[str, ...] = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
_SUPPORTED_LOCALE_SET: frozenset[str] = frozenset(SUPPORTED_SURVIVAL_LOCALES)

LensTrioMode = Literal['menu_ingredients', 'otc_packaging', 'trade_bargain_anchor']
LENS_TRIO_MODES: frozenset[str] = frozenset(('menu_ingredients', 'otc_packaging', 'trade_bargain_anchor'))

_IOS_STEERING_SURFACES: frozenset[str] = frozenset((
    'ios',
    'ios_native',
    'iosnative',
    'ios_app',
    'iosapp',
    'storekit',
    'app_store',
    'appstore',
    'apple_iap',
    'appleiap',
    'ipados',
    'iphoneos',
))

IOS_STEERING_FORBIDDEN_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/expense',
    'go2china.space/survival',
    'go2china.space/pricing',
    'go2china.space/pay',
    'go2china.space/buy',
    'go2china.space/start',
    'buy on web',
    'buy on our website',
    'cheaper on web',
    'save on web',
    'web checkout',
    'pay on web',
    '0% apple',
    'avoid apple',
    'bypass iap',
    'external checkout',
    'external payment',
    '网页购买更便宜',
    '网页端购买',
    '官网直充免苹果税',
    '网页端支付更省钱',
    '官网购买更省',
    '网页更便宜',
)

_IOS_STEERING_RE = re.compile(
    r'(?i)(?:'
    r'go2china\.space/(?:[a-z]{2}(?:-[a-z]+)?/)?(?:checkout|expense|survival|pricing|pay|buy|start)(?:/|\b)|'
    r'\b(?:buy|pay|purchase|cheaper|save|subscribe|upgrade|order|checkout)\s+(?:directly\s+)?(?:on|via|through|at)\s+(?:the\s+|our\s+|my\s+)?(?:web(?:site)?|site|online\s+store)\b|'
    r'\b(?:web|external)\s+(?:checkout|payment|billing|store)\b|'
    r'\b(?:0%\s*apple|avoid\s+apple(?:\s+fee|\s+tax)?|bypass\s+(?:iap|app\s*store))\b|'
    r'网页(?:端)?(?:购买|下单|支付|充值|更便宜|直充)|官网(?:端)?(?:直充|购买|下单|支付)|免苹果税|绕过(?:内购|苹果)'
    r')'
)

# Anti-counterfeit + fake-market blacklist (runs on NFKC + Cf-stripped text).
_EXTRA_COUNTERFEIT_RE = re.compile(
    r'(?i)(?:'
    r'高仿|超A|A货|原单假货|仿牌|仿品|精仿|假货|假包|假表|山寨名牌|复刻表|水货假表|假冒品牌|'
    r'一比一(?:复刻|高仿|定制|原单|名牌)?|1比1(?:复刻|高仿)?|1:1(?:复刻|高仿)|'
    r'三元里皮具城|三元里皮具|站西钟表城|站西表城|罗湖商业城|秀水街(?:仿品|高仿|假货|复刻|A货|假包|假表)|莆田鞋(?:\s*1:1)?|莆田\s*1:1|'
    r'\b(?:counterfeit|superfake|knock[\s-]?off|fake\s+(?:luxury|bag|watch|designer)|'
    r'replica\s+(?:watch|bag|shoes?|brand|designer)|1:1\s+replica|imitation\s+brand|bootleg\s+luxury)\b|'
    r'contrefa[çc]on|fausse\s+marque|f[äa]lschung|偽ブランド|コピー品|짝퉁|이미테이션|подделк|контрафакт|falsificaci[oó]n'
    r')'
)

# Guide commission / kickback / rebate blacklist (runs on NFKC + Cf-stripped text).
_GUIDE_COMMISSION_RE = re.compile(
    r'(?i)(?:'
    r'导购返佣|购物返佣|返佣|回扣|提成|抽成|茶水费|人头费|拉客提成|购物返点|渠道返点|'
    r'\b(?:shopping\s+commission|guide\s+commission|commission|kick[\s-]?backs?|rebates?|'
    r'finder\'?s\s+fee|referral\s+(?:fee|bonus|commission))\b'
    r')'
)

# Non-clinical OTC redline text catch net (ZH/EN/FR/DE/ES/JA/KO/RU; runs on NFKC + Cf-stripped text).
_OTC_CLINICAL_FORBIDDEN_RE = re.compile(
    r'(?i)(?:'
    r'您患有|你得了|确诊为|临床诊断|医疗诊断|(?<!非)处方(?:建议|推荐|指导|方案)|开处方|'
    r'建议(?:您|你)?(?:配合|搭配|服用|吃|口服|用药|加服|联用)|应该(?:吃|服用|口服)|推荐(?:服用|剂量|用药)|用药剂量(?:建议|指导)?|'
    r'(?:每次|一次|每日|每天|一日|一天)\s*(?:服用|口服|服|吃|喝)?\s*(?:\d+|[一二两三四五六七八九十半]+)\s*(?:次|片|粒|颗|袋|包|丸|滴|支|毫升|毫克|ml|mg)|'
    r'吃\s*(?:\d+|[一二两三四五六七八九十半]+)\s*(?:片|粒|颗|袋|包|丸)|'
    r'应该吃(?:阿莫西林|头孢|布洛芬|抗生素|消炎药|处方药)|'
    r'(?:可以|能够|有效|快速)?治好|包治|根治|药到病除|治愈保证|疗效保证|'
    r'\b(?:clinical\s+diagnosis|prescribe(?:\s+you)?|prescription\s+(?:advice|recommendation|guidance|plan)|'
    r'take\s+(?:\d+|one|two|three|four|half)\s*(?:pills?|tablets?|capsules?|ml|mg)|'
    r'dosage\s*[:：]\s*(?:\d+(?:\.\d+)?\s*(?:mg|ml|mcg|g|pills?|tablets?|capsules?)?|one|two|three|half|take)|'
    r'(?:amoxicillin|azithromycin|cephalosporin|antibiotics?)\s+\d+\s*(?:mg|ml)|'
    r'\d+\s*(?:mg|ml|mcg|g)\s*(?:once|twice|three\s+times|\d+\s*times)?\s*(?:a\s+day|daily|every\s+\d+\s*h(?:ours?)?)|'
    r'(?:recommended|suggested)\s+(?:dose|dosage)|dosage\s+(?:advice|recommendation|guide)|'
    r'you\s+(?:may\s+|might\s+)?have\s+(?:pneumonia|flu|infection|covid|diabetes|hypertension|bronchitis|strep)|'
    r'guaranteed\s+cure|will\s+cure|cures?\s+(?:flu|pneumonia|infection|covid|diabetes|cancer))\b|'
    r'\b(?:posologie|dose\s+recommand[ée]e|prenez\s+\d+|diagnostic\s+clinique|gu[ée]rison\s+garantie|vous\s+souffrez\s+de)\b|'
    r'\b(?:empfohlene\s+dosierung|dosierungsempfehlung|nehmen\s+sie\s+\d+|klinische\s+diagnose|heilversprechen)\b|'
    r'\b(?:dosis\s+recomendada|diagn[óo]stico\s+cl[íi]nico)\b|'
    r'推奨用量|臨床診断|권장\s*복용량|임상\s*진단|рекомендуемая\s+доза|клинический\s+диагноз'
    r')'
)

OTC_NON_CLINICAL_WARNING_ZH = (
    '仅包装物理标识识别，如需了解药物成分、适应症或用法用量，请将本药盒直接出示给执业药师或拨打 120'
)
OTC_PHARMACIST_BRIGHTFACE_CARD_ZH = '您好，请问这种药的成分、适用人群和注意事项是什么？谢谢！'


class SurvivalBridgeError(ValueError):
    """Base validation error for B113-D Survival Bridge / AI Lens Trio / Expense Pack."""


class SurvivalBridgeDisabledError(RuntimeError):
    """Raised fail-closed when a feature switch is off, missing, or invalid."""


class SurvivalComplianceError(SurvivalBridgeError):
    """Raised fail-closed on Apple 3.1.1 steering, counterfeit, kickback, or OTC clinical boundary violations."""


def normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in _SUPPORTED_LOCALE_SET else 'en'


def _switch_is_on(name: str, env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    raw = source.get(name, 'off')
    if not isinstance(raw, str):
        return False
    normalized = raw.strip().lower()
    if normalized not in _MODES_OFF_ON:
        return False
    return normalized == 'on'


def is_survival_bridge_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed switch for Super-App Survival Bridge (default 'off')."""
    return _switch_is_on(SWITCH_SURVIVAL_BRIDGE_ENABLED, env)


def is_ai_lens_trio_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed switch for AI Lens Trio offline workbench (default 'off')."""
    return _switch_is_on(SWITCH_AI_LENS_TRIO_ENABLED, env)


def is_expense_pack_commercial_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed commercial switch for the $9.99 Concur/Expensify Expense Pack."""
    return is_expense_pack_enabled(env=env)


def require_survival_bridge_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_survival_bridge_enabled(env):
        raise SurvivalBridgeDisabledError('survival_bridge_disabled_fail_closed')


def require_ai_lens_trio_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_ai_lens_trio_enabled(env):
        raise SurvivalBridgeDisabledError('ai_lens_trio_disabled_fail_closed')


def require_expense_pack_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_expense_pack_commercial_enabled(env):
        raise SurvivalBridgeDisabledError('expense_pack_disabled_fail_closed')


# ---------------------------------------------------------------------------
# Apple 3.1.1 Anti-Steering & Shared PII / Anti-Counterfeit / Zero-Kickback Guards
# ---------------------------------------------------------------------------

def normalize_surface(surface: str | None) -> str:
    folded = normalize_for_security_scan(surface or '').strip().lower()
    collapsed = re.sub(r'[\s\-]+', '_', folded)
    return re.sub(r'_+', '_', collapsed).strip('_')


def is_ios_surface(surface: str | None) -> bool:
    return normalize_surface(surface) in _IOS_STEERING_SURFACES


def assert_no_ios_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1 across normalized iOS surfaces (`ios`, `ios_native`, `storekit`, `app_store`, `apple_iap`, `ipados`)."""
    if not is_ios_surface(surface):
        return
    normalized = re.sub(r'\s+', ' ', normalize_for_security_scan(text_or_url or '')).strip().lower()
    if _IOS_STEERING_RE.search(normalized):
        raise SurvivalComplianceError('apple_3_1_1_steering_prohibited')
    for term in IOS_STEERING_FORBIDDEN_TERMS:
        if term in normalized:
            raise SurvivalComplianceError(f'apple_3_1_1_steering_prohibited: {term!r}')


def assert_zero_pii(
    value: Any,
    *,
    context: str = 'survival_bridge',
    forbid_room_number: bool = True,
    allow_nmpa_and_ean13: bool = False,
) -> None:
    """Strict NFKC/Cf-normalized zero-PII guard rejecting IDs, passports, cards/BINs, phones, emails, WeChat IDs, rooms."""
    if isinstance(value, str):
        norm = normalize_for_security_scan(value)
        reason = find_extended_pii_reason(
            norm,
            forbid_room_number=forbid_room_number,
            allow_nmpa_and_ean13=allow_nmpa_and_ean13,
        )
        if reason is not None:
            raise SensitiveDataError(f'sensitive data forbidden in {context}: {reason}')
        # Also run commerce pii_guard on NMPA/EAN-13-exempted normalized string to catch CVVs & Luhn PANs.
        check_target = _strip_exempt_tokens(norm, allow_nmpa_and_ean13=allow_nmpa_and_ean13)
        assert_no_sensitive_data(check_target, context=context)
        return
    if isinstance(value, Mapping):
        for k, v in value.items():
            assert_no_sensitive_data({k: None}, context=context)
            assert_zero_pii(
                v,
                context=f'{context}.{k}',
                forbid_room_number=forbid_room_number,
                allow_nmpa_and_ean13=allow_nmpa_and_ean13,
            )
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_zero_pii(
                item,
                context=context,
                forbid_room_number=forbid_room_number,
                allow_nmpa_and_ean13=allow_nmpa_and_ean13,
            )
        return
    assert_no_sensitive_data(value, context=context)


def assert_legitimate_goods_only(value: Any, *, context: str = 'trade_bargain_anchor') -> None:
    """Strictly prohibit counterfeit/replica/fake-market goods AND guide commission/kickback steering."""
    if isinstance(value, str):
        normalized = normalize_for_security_scan(value)
        try:
            assert_no_counterfeit_content(normalized, context=context)
        except FactFailure as exc:
            raise SurvivalComplianceError(f'counterfeit_prohibited in {context}') from exc
        if _EXTRA_COUNTERFEIT_RE.search(normalized):
            raise SurvivalComplianceError(f'counterfeit_prohibited in {context}')
        if _GUIDE_COMMISSION_RE.search(normalized):
            raise SurvivalComplianceError(f'guide_commission_prohibited in {context}')
        return
    if isinstance(value, Mapping):
        for k, v in value.items():
            assert_legitimate_goods_only(str(k), context=f'{context}.key')
            assert_legitimate_goods_only(v, context=f'{context}.{k}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_legitimate_goods_only(item, context=context)


# ---------------------------------------------------------------------------
# 8-Language Mandatory Disclaimers & Invoice Category Labels
# ---------------------------------------------------------------------------

CROSS_CONTAMINATION_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'zh': (
        '交叉污染风险声明：后厨可能存在共用炒锅、油锅、砧板、酱汁或高汤的情况，本卡片与菜单识别无法保证 100% 无致敏原残留。'
        '重度过敏者请务必向店员当面确认并随身携带急救药物，突发过敏请立即拨打 120。'
    ),
    'en': (
        'Cross-contamination notice: Restaurant kitchens may share woks, frying oil, cutting boards, sauces, or stocks. '
        'This card and menu scan cannot guarantee zero allergen traces. Confirm directly with staff, carry emergency '
        'medication if prescribed, and call 120 in an emergency.'
    ),
    'fr': (
        'Avis de contamination croisée : les cuisines peuvent partager woks, huiles, planches, sauces ou bouillons. '
        'Cette carte et l’analyse de menu ne garantissent pas l’absence totale de traces. Confirme avec le personnel '
        'et compose le 120 en cas d’urgence.'
    ),
    'ja': (
        '交差汚染に関する注意：厨房では中華鍋・揚げ油・まな板・調味料・だしを共用している場合があり、本カードや解析で'
        'アレルゲン微量混入ゼロを保証できません。必ず店員へ直接確認し、緊急時は 120 に通報してください。'
    ),
    'ru': (
        'Предупреждение о перекрёстном загрязнении: на кухне могут использоваться общие воки, масло, доски, соусы и бульоны. '
        'Карточка и сканер меню не гарантируют полное отсутствие следов аллергенов. Уточняй у персонала и при экстренной ситуации звони 120.'
    ),
    'es': (
        'Aviso de contaminación cruzada: las cocinas pueden compartir woks, aceite, tablas, salsas o caldos. '
        'Esta tarjeta y el análisis del menú no garantizan ausencia total de trazas. Confirma con el personal y llama al 120 en caso de emergencia.'
    ),
    'ko': (
        '교차 오염 안내: 주방에서 웍·식용유·도마·소스·육수를 공용할 수 있어 본 카드와 메뉴 분석만으로 알레르기 유발 물질 '
        '완전 배제를 보장할 수 없습니다. 반드시 직원에게 직접 확인하고 응급 시 120에 연락하세요.'
    ),
    'de': (
        'Hinweis zur Kreuzkontamination: Küchen können Woks, Frittieröl, Schneidebretter, Soßen oder Brühen gemeinsam nutzen. '
        'Diese Karte und die Menüprüfung garantieren keine völlige Allergenfreiheit. Bitte direkt beim Personal nachfragen und im Notfall 120 wählen.'
    ),
})

OTC_NON_CLINICAL_WARNING_I18N: Mapping[str, str] = MappingProxyType({
    'zh': OTC_NON_CLINICAL_WARNING_ZH,
    'en': (
        'Physical packaging marks only — no unverified drug or ingredient translation. '
        'To learn active ingredients, indications, or dosage, show this box directly to a licensed pharmacist or dial 120.'
    ),
    'fr': (
        'Identification des marquages physiques uniquement — aucune traduction non vérifiée de médicament ou d’ingrédient. '
        'Pour connaître la composition, les indications ou la posologie, montre cette boîte à un pharmacien agréé ou compose le 120.'
    ),
    'ja': (
        '外箱の物理表示のみ認識します（未審定の薬品名・成分翻訳は行いません）。'
        '成分・効能・用法用量を確認するには、この箱を薬剤師へ直接提示するか 120 にご連絡ください。'
    ),
    'ru': (
        'Распознаются только физические маркировки упаковки — без непроверенного перевода лекарств и состава. '
        'Чтобы узнать состав, показания или дозировку, покажи коробку лицензированному фармацевту или звони 120.'
    ),
    'es': (
        'Solo marcas físicas del envase — sin traducción no verificada de medicamentos ni ingredientes. '
        'Para conocer ingredientes, indicaciones o dosis, muestra esta caja a un farmacéutico autorizado o llama al 120.'
    ),
    'ko': (
        '포장 물리 표시만 인식하며 미검증 약품명·성분 번역은 제공하지 않습니다. '
        '성분·효능·복용법은 이 약 상자를 면허 약사에게 직접 보여주고 확인하거나 응급 시 120에 전화하세요.'
    ),
    'de': (
        'Nur Erkennung physischer Packungsmerkmale — keine ungeprüfte Übersetzung von Wirkstoffen oder Medikamenten. '
        'Für Inhaltsstoffe, Anwendungsgebiete oder Dosierung zeige diese Packung einer zugelassenen Apotheke oder wähle 120.'
    ),
})

OTC_PHARMACIST_SHOW_CARD_PROMPT_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '向执业药师出示中文大字卡',
    'en': 'Show Chinese Card to Licensed Pharmacist',
    'fr': 'Montrer la carte chinoise au pharmacien agréé',
    'ja': '薬剤師へ中国語大文字カードを提示',
    'ru': 'Показать фармацевту карточку на китайском',
    'es': 'Mostrar tarjeta en chino al farmacéutico autorizado',
    'ko': '면허 약사에게 중국어 큰 글씨 카드 보여주기',
    'de': 'Chinesische Großschrift-Karte in der Apotheke zeigen',
})

TRADE_ANCHOR_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '参考价格区间仅供正规特产与合规商贸议价参考；Go2China 严禁假货、高仿、侵权商品及任何导购返佣/回扣，请向正规商户索取购物凭证或发票。',
    'en': 'Reference price bands are for legitimate specialty and compliant trade bargaining only. Go2China strictly prohibits counterfeit goods, replica markets, and shopping commissions/kickbacks; request a formal merchant invoice.',
    'fr': 'Les fourchettes de prix concernent uniquement les spécialités locales et le commerce légal. Go2China interdit strictement toute contrefaçon et toute commission/rétrocommission ; demande une facture officielle.',
    'ja': '参考価格帯は正規特産品・合法商取引の目安です。Go2Chinaは偽造品・コピー品および案内リベート・紹介料を厳禁します。正規店舗で領収書や発票を受け取ってください。',
    'ru': 'Ориентиры цен предназначены только для легальных сувениров и законной торговли. Go2China строго запрещает контрафакт и комиссии/откаты; запрашивай официальный чек.',
    'es': 'Los rangos de precios son solo para especialidades legítimas y comercio legal. Go2China prohíbe estrictamente falsificaciones y comisiones ocultas; solicita factura oficial.',
    'ko': '참고 가격대는 정품 특산품 및 합법적 상거래 협상 전용입니다. Go2China는 모조품·위조품과 쇼핑 리베이트·수수료를 엄격히 금지하며 정식 영수증 발급을 권장합니다.',
    'de': 'Preisspannen gelten ausschließlich für legale Spezialitäten und regulären Handel. Go2China verbietet Fälschungen sowie Provisionen/Kickbacks strikt; verlange stets eine offizielle Rechnung.',
})

INVOICE_CATEGORY_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'e_fapiao': MappingProxyType({
        'zh': '数电票（全电电子发票）',
        'en': 'Digital E-Fapiao (数电票)',
        'fr': 'E-Fapiao numérique (数电票)',
        'ja': 'デジタル電子発票（数電票）',
        'ru': 'Цифровой эл. счёт-фактура (数电票)',
        'es': 'E-Fapiao digital (数电票)',
        'ko': '전자 영수증(수뎬퍄오 / 数电票)',
        'de': 'Digitales E-Fapiao (数电票)',
    }),
    'regular_fapiao': MappingProxyType({
        'zh': '增值税普通发票',
        'en': 'General VAT Fapiao (普通发票)',
        'fr': 'Facture TVA ordinaire (普通发票)',
        'ja': '増値税普通発票（普通发票）',
        'ru': 'Обычный счёт-фактура НДС (普通发票)',
        'es': 'Factura IVA ordinaria (普通发票)',
        'ko': '일반 부가가치세 영수증 (普通发票)',
        'de': 'Allgemeines MwSt.-Fapiao (普通发票)',
    }),
    'special_fapiao': MappingProxyType({
        'zh': '增值税专用发票',
        'en': 'Special VAT Fapiao (增值税专用发票)',
        'fr': 'Facture TVA spéciale (增值税专用发票)',
        'ja': '増値税専用発票（增值税专用发票）',
        'ru': 'Специальный счёт-фактура НДС (增值税专用发票)',
        'es': 'Factura IVA especial (增值税专用发票)',
        'ko': '부가가치세 전용 세금계산서 (增值税专用发票)',
        'de': 'Spezielles MwSt.-Fapiao (增值税专用发票)',
    }),
    'non_tax_summary': MappingProxyType({
        'zh': '非税务商旅报销凭证摘要',
        'en': 'Non-Tax Expense Summary (非税务凭证)',
        'fr': 'Résumé de frais hors facture fiscale',
        'ja': '非税務・経費精算サマリー',
        'ru': 'Сводка расходов (не налоговый счёт)',
        'es': 'Resumen de gastos (sin validez fiscal)',
        'ko': '비세무 경비 정산 요약',
        'de': 'Spesenübersicht (keine Steuerrechnung)',
    }),
})

EXPENSE_PACK_UI_COPY_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'title': MappingProxyType({
        'zh': '英文商旅报销单包（Concur / Expensify）',
        'en': 'English Business Expense Pack (Concur / Expensify)',
        'fr': 'Pack notes de frais en anglais (Concur / Expensify)',
        'ja': '英語ビジネス経費精算パック（Concur / Expensify）',
        'ru': 'Пакет отчётности на английском (Concur / Expensify)',
        'es': 'Pack de gastos de viaje en inglés (Concur / Expensify)',
        'ko': '영문 출장 경비 정산팩 (Concur / Expensify)',
        'de': 'Englisches Geschäftsreise-Spesenpaket (Concur / Expensify)',
    }),
    'non_tax_notice': MappingProxyType({
        'zh': '非税务发票凭证（Non-Tax-Invoice Summary），支持标注数电票/普通发票类别与参考汇率，严禁写入身份证/护照/银行卡号。',
        'en': 'Non-Tax-Invoice Summary supporting Digital E-Fapiao / General Fapiao category tags and reference FX notes. Zero ID, passport, or bank card numbers.',
        'fr': 'Résumé hors facture fiscale prenant en charge les catégories e-fapiao/fapiao et les taux de change indicatifs. Zéro passeport, pièce d’identité ou carte bancaire.',
        'ja': '非税務発票サマリー。数電票・普通発票区分と参考為替メモに対応し、身分証・パスポート・銀行カード番号は一切記録しません。',
        'ru': 'Не налоговый счёт-фактура. Поддерживает отметки e-fapiao / обычного счёта и справочный курс валют; без паспорта, ID и номеров карт.',
        'es': 'Resumen sin validez fiscal compatible con etiquetas e-fapiao/fapiao y tipo de cambio de referencia. Cero pasaportes, DNI ni tarjetas bancarias.',
        'ko': '비세무 정산 요약으로 전자 영수증(수뎬퍄오)/일반 영수증 구분과 참고 환율 메모를 지원하며 신분증·여권·카드 번호를 절대 저장하지 않습니다.',
        'de': 'Keine Steuerrechnung; unterstützt E-Fapiao-/Fapiao-Kategorien und Referenzkurs-Notizen. Strikt ohne Ausweis-, Pass- oder Bankkartennummern.',
    }),
})


# ---------------------------------------------------------------------------
# 1. Super-App Table-QR Screenshot Glossary + 8-Lang -> Pure Chinese BrightFace Card
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TableQRGlossaryItem:
    item_id: str
    category: Literal[
        'dining_mode',
        'spice_flavor',
        'ice_sugar',
        'dietary_exclusion',
        'checkout_action',
        'service_invoice',
    ]
    zh_label: str
    aliases_zh: tuple[str, ...]
    pinyin: str
    meaning: Mapping[str, str]
    action_tip: Mapping[str, str]


TABLE_QR_GLOSSARY: tuple[TableQRGlossaryItem, ...] = (
    TableQRGlossaryItem(
        item_id='dine_in',
        category='dining_mode',
        zh_label='堂食',
        aliases_zh=('堂食', '店内就餐', '在店吃'),
        pinyin='táng shí',
        meaning=MappingProxyType({
            'zh': '堂食（在餐厅内就餐）',
            'en': 'Dine-in (eat at the restaurant table)',
            'fr': 'Sur place (manger à ta table)',
            'ja': '店内飲食（テーブルで食事）',
            'ru': 'В зале (поесть за столиком)',
            'es': 'Comer en el local (en mesa)',
            'ko': '매장 식사 (테이블에서 식사)',
            'de': 'Vor Ort essen (im Restaurant)',
        }),
        action_tip=MappingProxyType({
            'zh': '扫码后首先选「堂食」，菜品将直接送到当前桌号。',
            'en': 'Select this first after scanning the table QR so dishes come to your table.',
            'fr': 'Choisis cette option après le scan pour être servi à ta table.',
            'ja': 'QR読み取り後にこれを選ぶと、料理がテーブルに届きます。',
            'ru': 'Выбери этот вариант после сканирования QR, чтобы заказ принесли к столу.',
            'es': 'Elige esta opción tras escanear el QR para que sirvan en tu mesa.',
            'ko': 'QR 스캔 후 이를 선택하면 음식이 테이블로 서빙됩니다.',
            'de': 'Wähle dies nach dem QR-Scan, damit das Essen an deinen Tisch gebracht wird.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='takeout',
        category='dining_mode',
        zh_label='外带 / 打包',
        aliases_zh=('外带', '打包', '自提', '外带打包'),
        pinyin='wài dài / dǎ bāo',
        meaning=MappingProxyType({
            'zh': '外带 / 打包带走',
            'en': 'Takeaway / pack to go',
            'fr': 'À emporter',
            'ja': 'テイクアウト・持ち帰り',
            'ru': 'С собой / навынос',
            'es': 'Para llevar',
            'ko': '포장 / 테이크아웃',
            'de': 'Zum Mitnehmen',
        }),
        action_tip=MappingProxyType({
            'zh': '需在取餐口凭取餐号领取，部分门店会收 1–2 元打包盒费。',
            'en': 'Pick up at the counter with your order number; a small 1–2 RMB box fee may apply.',
            'fr': 'Retrait au comptoir avec ton numéro ; un supplément emballage de 1–2 RMB peut s’appliquer.',
            'ja': '番号が呼ばれたらカウンターで受取。容器代（1〜2元）がかかる場合があります。',
            'ru': 'Забери у стойки по номеру заказа; возможен сбор 1–2 юаня за упаковку.',
            'es': 'Recoge en barra con tu número; puede aplicarse un cargo de 1–2 RMB por envase.',
            'ko': '주문 번호로 카운터에서 수령하며 포장 용기비 1~2위안이 추가될 수 있습니다.',
            'de': 'Abholung an der Theke mit Abholnummer; ggf. 1–2 RMB Verpackungsgebühr.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='no_spicy',
        category='spice_flavor',
        zh_label='免辣 / 不辣',
        aliases_zh=('免辣', '不辣', '不要辣', '去辣'),
        pinyin='miǎn là / bù là',
        meaning=MappingProxyType({
            'zh': '免辣 / 完全不放辣椒',
            'en': 'No spice / zero chili',
            'fr': 'Sans piment / non épicé',
            'ja': '辛さなし（唐辛子抜き）',
            'ru': 'Без острого / без перца',
            'es': 'Sin picante / nada de chile',
            'ko': '안 맵게 / 고추 빼기',
            'de': 'Nicht scharf / ohne Chili',
        }),
        action_tip=MappingProxyType({
            'zh': '川湘菜底汤可能自带微辣，重度忌辣建议配合大字卡片再次确认。',
            'en': 'In Sichuan/Hunan spots, base broth may still contain chili; confirm with the big-text card.',
            'fr': 'Dans les restaurants du Sichuan/Hunan, le bouillon peut rester relevé ; confirme avec la carte.',
            'ja': '四川・湖南料理はベーススープに辛味がある場合があるため、大文字カードでも確認を。',
            'ru': 'В сычуаньских и хунаньских местах бульон бывает острым — уточни по карточке.',
            'es': 'En locales de Sichuan/Hunan el caldo base puede picar; confirma con la tarjeta grande.',
            'ko': '사천·후난 식당은 기본 육수에 매운맛이 있을 수 있으니 큰 글씨 카드로 확인하세요.',
            'de': 'In Sichuan-/Hunan-Lokalen kann die Grundbrühe scharf sein; mit der Großschrift-Karte absichern.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='mild_spicy',
        category='spice_flavor',
        zh_label='微辣',
        aliases_zh=('微辣', '少辣'),
        pinyin='wēi là',
        meaning=MappingProxyType({
            'zh': '微辣（轻微辣度）',
            'en': 'Mildly spicy',
            'fr': 'Légèrement épicé',
            'ja': 'ピリ辛（控えめ）',
            'ru': 'Слабоострый',
            'es': 'Poco picante',
            'ko': '약간 매운맛',
            'de': 'Leicht scharf',
        }),
        action_tip=MappingProxyType({
            'zh': '成都/重庆等地「微辣」往往等同其他地区中辣，不耐辣优先选免辣。',
            'en': 'In Chengdu/Chongqing, mild can feel medium-hot elsewhere; choose no spice if sensitive.',
            'fr': 'À Chengdu/Chongqing, « léger » équivaut souvent à moyen ailleurs.',
            'ja': '成都・重慶では「微辣」でも中辛相当のことがあります。',
            'ru': 'В Чэнду и Чунцине «слабоострый» часто ощущается как средне-острый.',
            'es': 'En Chengdu/Chongqing el nivel suave puede sentirse medio-alto.',
            'ko': '청두·충칭에서는 약간 매운맛도 꽤 매울 수 있습니다.',
            'de': 'In Chengdu/Chongqing entspricht „mild“ oft mittelscharf anderswo.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='less_ice',
        category='ice_sugar',
        zh_label='少冰 / 去冰',
        aliases_zh=('少冰', '去冰', '常温', '热饮'),
        pinyin='shǎo bīng / qù bīng',
        meaning=MappingProxyType({
            'zh': '少冰 / 去冰（奶茶与咖啡常用）',
            'en': 'Less ice / no ice (tea & coffee)',
            'fr': 'Peu de glaçons / sans glaçons',
            'ja': '氷少なめ・氷なし',
            'ru': 'Меньше льда / без льда',
            'es': 'Poco hielo / sin hielo',
            'ko': '얼음 적게 / 얼음 빼기',
            'de': 'Wenig Eis / ohne Eis',
        }),
        action_tip=MappingProxyType({
            'zh': '在规格弹窗中点「去冰」仍为冷饮；想喝常温或热饮请选「常温 / 热」。',
            'en': 'No ice is still chilled; pick 常温 for room temperature or 热 for hot.',
            'fr': '« Sans glaçons » reste frais ; choisis 常温 (ambiant) ou 热 (chaud).',
            'ja': '「去冰」は冷たいままです。常温は「常温」、ホットは「热」を選択。',
            'ru': '«Без льда» остаётся холодным; для комнатной температуры выбери 常温, для горячего — 热.',
            'es': '«Sin hielo» sigue siendo frío; elige 常温 para temperatura ambiente o 热 para caliente.',
            'ko': '‘얼음 빼기’도 차가운 음료입니다. 미지근함은 常温, 따뜻함은 热을 선택하세요.',
            'de': '„Ohne Eis“ ist weiter gekühlt; wähle 常温 für Zimmertemperatur oder 热 für heiß.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='less_sugar',
        category='ice_sugar',
        zh_label='少糖 / 无糖',
        aliases_zh=('少糖', '半糖', '微糖', '无糖', '不另外加糖'),
        pinyin='shǎo táng / wú táng',
        meaning=MappingProxyType({
            'zh': '少糖 / 微糖 / 不另外加糖',
            'en': 'Less sugar / no added sugar',
            'fr': 'Moins sucré / sans sucre ajouté',
            'ja': '甘さ控えめ・無糖（加糖なし）',
            'ru': 'Меньше сахара / без добавления сахара',
            'es': 'Menos azúcar / sin azúcar añadido',
            'ko': '덜 달게 / 무가당',
            'de': 'Weniger Zucker / ohne Zuckerzusatz',
        }),
        action_tip=MappingProxyType({
            'zh': '「不另外加糖」指不额外加糖浆，但珍珠或果酱本身可能含糖。',
            'en': 'No added sugar skips syrup, though pearls or fruit jams may still contain sugar.',
            'fr': 'Sans sucre ajouté exclut le sirop, mais perles ou confitures peuvent être sucrées.',
            'ja': 'シロップは入りませんが、タピオカやフルーツソース自体は甘い場合があります。',
            'ru': 'Сироп не добавляют, но топпинги и фруктовое пюре могут содержать сахар.',
            'es': 'Sin jarabe extra, aunque perlas o mermeladas pueden llevar azúcar.',
            'ko': '시럽은 빠지지만 타피오카 펄이나 과일청 자체에는 당분이 있을 수 있습니다.',
            'de': 'Kein zusätzlicher Sirup; Toppings oder Fruchtsaucen können dennoch Zucker enthalten.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='no_cilantro',
        category='dietary_exclusion',
        zh_label='不要香菜 / 葱蒜',
        aliases_zh=('不要香菜', '免香菜', '不要葱', '不要蒜', '忌口备注'),
        pinyin='bú yào xiāng cài',
        meaning=MappingProxyType({
            'zh': '不要香菜 / 免葱蒜（忌口备注）',
            'en': 'No cilantro / no scallion or garlic',
            'fr': 'Sans coriandre / sans ciboule ni ail',
            'ja': 'パクチー抜き・ネギ・ニンニク抜き',
            'ru': 'Без кинзы / без зелёного лука и чеснока',
            'es': 'Sin cilantro / sin cebolleta ni ajo',
            'ko': '고수 빼기 / 파·마늘 빼기',
            'de': 'Ohne Koriander / ohne Frühlingszwiebel & Knoblauch',
        }),
        action_tip=MappingProxyType({
            'zh': '常见于结算页底部「备注 / 忌口」快捷标签，点击即可自动填入。',
            'en': 'Usually appears as a quick tag in the Notes/Remarks box right before checkout.',
            'fr': 'Apparaît souvent en étiquette rapide dans la zone Remarques avant le paiement.',
            'ja': '会計直前の「備考（备注）」欄のクイックタグから選べます。',
            'ru': 'Обычно находится в быстрых тегах в поле «Примечание» перед оплатой.',
            'es': 'Suele aparecer como etiqueta rápida en el campo Notas justo antes de pagar.',
            'ko': '결제 직전 ‘메모(备注)’ 칸의 빠른 태그에서 바로 선택할 수 있습니다.',
            'de': 'Erscheint meist als Schnell-Tag im Notizfeld direkt vor dem Bezahlen.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='add_to_cart',
        category='checkout_action',
        zh_label='加入购物车 / 选好了',
        aliases_zh=('加入购物车', '选好了', '加购'),
        pinyin='jiā rù gòu wù chē / xuǎn hǎo le',
        meaning=MappingProxyType({
            'zh': '加入购物车 / 选好了（进入确认页）',
            'en': 'Add to cart / Done selecting',
            'fr': 'Ajouter au panier / J’ai choisi',
            'ja': 'カートに追加・注文決定へ',
            'ru': 'Добавить в корзину / Выбрано',
            'es': 'Añadir al carrito / Listo',
            'ko': '장바구니 담기 / 선택 완료',
            'de': 'In den Warenkorb / Fertig gewählt',
        }),
        action_tip=MappingProxyType({
            'zh': '页面右下角主按钮；点「选好了」进入订单核对，尚未扣款。',
            'en': 'Bottom-right primary button; opens order review before any payment is charged.',
            'fr': 'Bouton principal en bas à droite ; ouvre le récapitulatif avant tout paiement.',
            'ja': '右下のメインボタン。確認画面に進むだけで、まだ決済されません。',
            'ru': 'Главная кнопка внизу справа; открывает проверку заказа до оплаты.',
            'es': 'Botón principal abajo a la derecha; abre la revisión antes de cobrar.',
            'ko': '우측 하단 메인 버튼으로, 바로 결제되지 않고 주문 확인 화면으로 이동합니다.',
            'de': 'Haupttaste unten rechts; öffnet zuerst die Bestellprüfung ohne Abbuchung.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='place_order',
        category='checkout_action',
        zh_label='下单 / 提交订单',
        aliases_zh=('下单', '提交订单', '确认下单', '立即下单'),
        pinyin='xià dān / tí jiāo dìng dān',
        meaning=MappingProxyType({
            'zh': '下单 / 提交给后厨制作',
            'en': 'Place order / send to kitchen',
            'fr': 'Passer commande / envoyer en cuisine',
            'ja': '注文を確定（厨房へ送信）',
            'ru': 'Оформить заказ / отправить на кухню',
            'es': 'Realizar pedido / enviar a cocina',
            'ko': '주문하기 / 주방으로 전송',
            'de': 'Bestellung absenden / an Küche senden',
        }),
        action_tip=MappingProxyType({
            'zh': '部分餐馆「先吃后付」会直接下单，另一些门店会先跳转到微信/支付宝付款。',
            'en': 'Some restaurants send straight to the kitchen (pay after meal); others pay upfront.',
            'fr': 'Certains restaurants envoient en cuisine (paiement après), d’autres demandent de payer avant.',
            'ja': '食後払いの店はそのまま調理開始、先払いの店は決済画面へ進みます。',
            'ru': 'В одних заведениях заказ сразу идёт на кухню (оплата позже), в других — предоплата.',
            'es': 'Algunos locales envían directo a cocina (pago al final) y otros cobran al momento.',
            'ko': '후불 매장은 바로 조리가 시작되며, 선불 매장은 결제 화면으로 이어집니다.',
            'de': 'Manche Lokale schicken direkt an die Küche (Zahlung danach), andere kassieren vorab.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='pay_bill',
        category='checkout_action',
        zh_label='结账 / 去结算 / 买单',
        aliases_zh=('结账', '去结算', '买单', '立即支付', '确认支付'),
        pinyin='jié zhàng / mǎi dān',
        meaning=MappingProxyType({
            'zh': '结账 / 买单（发起付款）',
            'en': 'Checkout / Pay bill now',
            'fr': 'Payer l’addition / Passer au paiement',
            'ja': 'お会計・決済へ進む',
            'ru': 'Оплатить счёт / Перейти к оплате',
            'es': 'Pagar la cuenta / Finalizar pago',
            'ko': '결제하기 / 계산하기',
            'de': 'Bezahlen / Zur Kasse',
        }),
        action_tip=MappingProxyType({
            'zh': '核对人数茶位费与总金额后再确认支付；超 200 元外卡支付可能有 3% 手续费。',
            'en': 'Check tea/cover fee & total before paying; >200 RMB on foreign cards may carry a 3% fee.',
            'fr': 'Vérifie le total et les couverts ; au-delà de 200 RMB par carte étrangère, 3 % de frais peuvent s’appliquer.',
            'ja': '席料・合計を確認してから決済。海外カードは200元超で3%手数料がかかる場合があります。',
            'ru': 'Проверь итоговую сумму и сбор за чай; свыше 200 юаней по иностранной карте возможна комиссия 3%.',
            'es': 'Revisa cubierto y total antes de pagar; >200 RMB con tarjeta extranjera puede tener 3% de comisión.',
            'ko': '자릿세와 총액을 확인하세요. 해외카드는 200위안 초과 시 3% 수수료가 붙을 수 있습니다.',
            'de': 'Prüfe Gedeckgebühr & Summe; über 200 RMB fallen bei Auslandskarten oft 3 % Gebühr an.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='call_staff',
        category='service_invoice',
        zh_label='呼叫服务员',
        aliases_zh=('呼叫服务员', '叫服务员', '呼叫'),
        pinyin='hū jiào fú wù yuán',
        meaning=MappingProxyType({
            'zh': '呼叫服务员到桌边协助',
            'en': 'Call waiter / staff to your table',
            'fr': 'Appeler un serveur à ta table',
            'ja': '店員をテーブルへ呼ぶ',
            'ru': 'Позвать официанта к столику',
            'es': 'Llamar al camarero a tu mesa',
            'ko': '직원 호출 (테이블로 부르기)',
            'de': 'Servicepersonal an den Tisch rufen',
        }),
        action_tip=MappingProxyType({
            'zh': '遇到过敏确认、需要餐具或不会操作小程序时，点此按钮再出示大字卡。',
            'en': 'Tap when you need utensils, help with the mini-program, or to show your allergy card.',
            'fr': 'Idéal pour demander de l’aide, des couverts ou montrer ta carte d’allergies.',
            'ja': 'カトラリー追加やアレルギー確認時に押して、大文字カードを提示しましょう。',
            'ru': 'Нажми, если нужна помощь, приборы или нужно показать карточку аллергии.',
            'es': 'Úsalo si necesitas cubiertos, ayuda con la app o mostrar tu tarjeta de alergias.',
            'ko': '수저 요청이나 알레르기 확인이 필요할 때 누르고 큰 글씨 카드를 보여주세요.',
            'de': 'Tippe hier für Besteck, Hilfe oder um deine Allergiekarte zu zeigen.',
        }),
    ),
    TableQRGlossaryItem(
        item_id='request_fapiao',
        category='service_invoice',
        zh_label='开发票 / 数电票',
        aliases_zh=('开发票', '数电票', '电子发票', '发票'),
        pinyin='kāi fā piào / shù diàn piào',
        meaning=MappingProxyType({
            'zh': '申请开具电子发票 / 数电票',
            'en': 'Request invoice / Digital E-Fapiao',
            'fr': 'Demander une facture / E-Fapiao',
            'ja': '領収書・電子発票（数電票）を申請',
            'ru': 'Запросить счёт-фактуру / E-Fapiao',
            'es': 'Solicitar factura / E-Fapiao',
            'ko': '영수증 / 전자 영수증(수뎬퍄오) 요청',
            'de': 'Rechnung / E-Fapiao anfordern',
        }),
        action_tip=MappingProxyType({
            'zh': '商旅报销可保留凭证截图，并在报销单包中标记为「数电票」或「普通发票」。',
            'en': 'Keep the merchant summary for corporate travel reimbursement and tag it in Expense Pack.',
            'fr': 'Conserve le justificatif et classe-le en E-Fapiao ou facture ordinaire dans le Pack frais.',
            'ja': '出張精算用に控えを保存し、経費パックで「数電票」「普通発票」区分を付けられます。',
            'ru': 'Сохрани квитанцию и отметь её категорию (e-fapiao / обычный счёт) в пакете расходов.',
            'es': 'Guarda el comprobante y etiquétalo como E-Fapiao o factura en el Pack de gastos.',
            'ko': '출장 정산용 증빙을 보관하고 정산팩에서 전자/일반 영수증 유형을 지정하세요.',
            'de': 'Bewahre den Beleg auf und markiere ihn im Spesenpaket als E-Fapiao oder Fapiao.',
        }),
    ),
)


def list_table_qr_glossary(
    locale: str = 'en',
    *,
    category: str | None = None,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    if enforce_switch:
        require_survival_bridge_enabled(env)
    loc = normalize_locale(locale)
    items = [item for item in TABLE_QR_GLOSSARY if category is None or item.category == category]
    return [
        {
            'item_id': item.item_id,
            'category': item.category,
            'zh_label': item.zh_label,
            'pinyin': item.pinyin,
            'meaning': item.meaning[loc],
            'action_tip': item.action_tip[loc],
            'locale': loc,
        }
        for item in items
    ]


def match_table_qr_screenshot_terms(
    ocr_text: str,
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Deterministically match WeChat/Alipay table-QR Chinese controls from normalized local OCR text."""
    if enforce_switch:
        require_survival_bridge_enabled(env)
    if not isinstance(ocr_text, str):
        raise SurvivalBridgeError('ocr_text must be a string')
    assert_zero_pii(ocr_text, context='table_qr_ocr', forbid_room_number=False, allow_nmpa_and_ean13=True)
    normalized = normalize_for_security_scan(ocr_text)
    loc = normalize_locale(locale)
    matched: list[dict[str, Any]] = []
    for item in TABLE_QR_GLOSSARY:
        hits = [alias for alias in item.aliases_zh if alias in normalized]
        if hits:
            matched.append({
                'item_id': item.item_id,
                'category': item.category,
                'zh_label': item.zh_label,
                'matched_tokens': hits,
                'pinyin': item.pinyin,
                'meaning': item.meaning[loc],
                'action_tip': item.action_tip[loc],
            })
    return {
        'schema_version': 'g2c-table-qr-guide.v1',
        'locale': loc,
        'matched_count': len(matched),
        'matched_controls': matched,
        'offline_only': True,
    }


# ---------------------------------------------------------------------------
# GB 7718 Priority Allergens + Sesame + Dietary Preferences -> BrightFace Card
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AllergenSpec:
    key: str
    gb7718_group: str
    zh_label: str
    names: Mapping[str, str]
    direct_keywords_zh: tuple[str, ...]
    direct_keywords_en: tuple[str, ...]
    hidden_sauce_keywords_zh: tuple[str, ...]
    hidden_sauce_note: Mapping[str, str]


GB7718_ALLERGENS: tuple[AllergenSpec, ...] = (
    AllergenSpec(
        key='peanut',
        gb7718_group='GB7718-Peanut',
        zh_label='花生及花生油',
        names=MappingProxyType({
            'zh': '花生',
            'en': 'Peanuts',
            'fr': 'Arachides',
            'ja': 'ピーナッツ（落花生）',
            'ru': 'Арахис',
            'es': 'Cacahuetes',
            'ko': '땅콩',
            'de': 'Erdnüsse',
        }),
        direct_keywords_zh=('花生', '落花生', '花生米', '花生碎', '花生酱', '花生油', '宫保', '口水鸡'),
        direct_keywords_en=('peanut', 'groundnut', 'arachis', 'kung pao'),
        hidden_sauce_keywords_zh=('沙茶酱', '花生油', '麻酱', '红油调料'),
        hidden_sauce_note=MappingProxyType({
            'zh': '粤菜/湘菜/凉拌菜常用花生油或沙茶酱，下单前请确认烹饪用油。',
            'en': 'Peanut oil and shacha sauce are common in stir-fries and cold dishes; confirm cooking oil.',
            'fr': 'L’huile d’arachide et la sauce shacha sont fréquentes ; vérifie l’huile de cuisson.',
            'ja': '中華炒めや冷菜には落花生油・沙茶醤が使われやすいため調理油を確認してください。',
            'ru': 'Арахисовое масло и соус шача часто используют при жарке — уточни масло.',
            'es': 'El aceite de cacahuete y la salsa shacha son comunes; confirma el aceite de cocina.',
            'ko': '볶음·냉채 요리에 땅콩기름이나 사차소스가 자주 쓰이므로 조리유를 확인하세요.',
            'de': 'Erdnussöl und Shacha-Soße sind verbreitet; bitte das verwendete Bratöl abklären.',
        }),
    ),
    AllergenSpec(
        key='tree_nuts',
        gb7718_group='GB7718-TreeNuts',
        zh_label='坚果（核桃、腰果、杏仁等）',
        names=MappingProxyType({
            'zh': '坚果（核桃、腰果、杏仁等）',
            'en': 'Tree nuts (walnuts, cashews, almonds)',
            'fr': 'Fruits à coque (noix, cajou, amandes)',
            'ja': '木の実・ナッツ類（くるみ・カシュー・アーモンド）',
            'ru': 'Орехи (грецкие, кешью, миндаль)',
            'es': 'Frutos secos (nueces, anacardos, almendras)',
            'ko': '견과류(호두·캐슈넛·아몬드)',
            'de': 'Schalenfrüchte (Walnüsse, Cashews, Mandeln)',
        }),
        direct_keywords_zh=('坚果', '核桃', '腰果', '杏仁', '巴旦木', '开心果', '松子', '榛子', '夏威夷果'),
        direct_keywords_en=('walnut', 'cashew', 'almond', 'pistachio', 'pine nut', 'hazelnut', 'tree nut'),
        hidden_sauce_keywords_zh=('五仁', '杏仁露', '核桃露', '坚果碎'),
        hidden_sauce_note=MappingProxyType({
            'zh': '中式糕点、饮品（杏仁露/核桃露）及凉菜撒料常含多种坚果。',
            'en': 'Pastries, nut-milk drinks, and cold dish toppings often contain mixed tree nuts.',
            'fr': 'Pâtisseries, boissons aux amandes et garnitures contiennent souvent des fruits à coque.',
            'ja': '中華菓子・杏仁ドリンク・前菜のトッピングにナッツ類が含まれることがあります。',
            'ru': 'Выпечка, ореховые напитки и посыпки часто содержат разные виды орехов.',
            'es': 'Pastelería, bebidas de almendra y toppings suelen contener frutos secos.',
            'ko': '중식 디저트, 아몬드 음료, 냉채 토핑에 견과류가 들어갈 수 있습니다.',
            'de': 'Gebäck, Nussgetränke und Toppings enthalten häufig gemischte Schalenfrüchte.',
        }),
    ),
    AllergenSpec(
        key='shellfish',
        gb7718_group='GB7718-Crustaceans',
        zh_label='虾蟹贝类海鲜',
        names=MappingProxyType({
            'zh': '虾蟹贝类',
            'en': 'Shellfish & crustaceans',
            'fr': 'Crustacés et mollusques',
            'ja': '甲殻類・貝類',
            'ru': 'Ракообразные и моллюски',
            'es': 'Mariscos y crustáceos',
            'ko': '갑각류·조개류',
            'de': 'Krebstiere & Weichtiere',
        }),
        direct_keywords_zh=('虾', '蟹', '螃蟹', '龙虾', '虾仁', '虾皮', '扇贝', '蛤蜊', '生蚝', '牡蛎', '鲍鱼', '海鲜', '贝类'),
        direct_keywords_en=('shrimp', 'prawn', 'crab', 'lobster', 'oyster', 'clam', 'scallop', 'shellfish', 'crustacean'),
        hidden_sauce_keywords_zh=('蚝油', 'XO酱', '沙茶酱', '虾酱', '虾油', '海鲜酱'),
        hidden_sauce_note=MappingProxyType({
            'zh': '素菜与炒青菜常加入「蚝油」「虾皮」或「XO酱」提鲜，须明确要求免放。',
            'en': 'Even vegetable stir-fries often use oyster sauce (蚝油), dried shrimp (虾皮), or XO sauce.',
            'fr': 'Même les légumes sautés contiennent souvent de la sauce huître (蚝油) ou sauce XO.',
            'ja': '野菜炒めにもオイスターソース（蚝油）や干しエビがよく使われます。',
            'ru': 'Даже в овощные блюда часто добавляют устричный соус (蚝油) и сушёные креветки.',
            'es': 'Incluso las verduras salteadas suelen llevar salsa de ostras (蚝油) o salsa XO.',
            'ko': '채소 볶음에도 굴소스(蚝油)나 건새우가 자주 들어가므로 빼 달라고 요청하세요.',
            'de': 'Selbst Gemüsegerichte enthalten oft Austernsauce (蚝油), Trockengarnelen oder XO-Soße.',
        }),
    ),
    AllergenSpec(
        key='fish',
        gb7718_group='GB7718-Fish',
        zh_label='鱼类及鱼制品',
        names=MappingProxyType({
            'zh': '鱼类',
            'en': 'Fish',
            'fr': 'Poisson',
            'ja': '魚類',
            'ru': 'Рыба',
            'es': 'Pescado',
            'ko': '생선',
            'de': 'Fisch',
        }),
        direct_keywords_zh=('鱼', '三文鱼', '鳕鱼', '鲈鱼', '鲫鱼', '黄花鱼', '鱼丸', '鱼豆腐', '金枪鱼'),
        direct_keywords_en=('fish', 'salmon', 'cod', 'tuna', 'anchovy', 'bonito'),
        hidden_sauce_keywords_zh=('鱼露', '鲣鱼', '木鱼花', '鱼汤'),
        hidden_sauce_note=MappingProxyType({
            'zh': '部分潮汕/东南亚风味汤底与蘸料含鱼露（鱼提取物），点餐前请确认。',
            'en': 'Broths and dipping sauces may contain fish sauce (鱼露) or bonito flakes.',
            'fr': 'Certains bouillons et sauces contiennent de la sauce de poisson (鱼露).',
            'ja': 'スープやつけダレに魚醤（鱼露）やかつおだしが含まれる場合があります。',
            'ru': 'Бульоны и соусы могут содержать рыбный соус (鱼露) или рыбный бульон.',
            'es': 'Algunos caldos y salsas llevan salsa de pescado (鱼露) o bonito.',
            'ko': '일부 육수와 디핑 소스에 피시소스(鱼露)나 생선 육수가 들어갈 수 있습니다.',
            'de': 'Brühen und Dips können Fischsauce (鱼露) oder Fischbrühe enthalten.',
        }),
    ),
    AllergenSpec(
        key='egg',
        gb7718_group='GB7718-Egg',
        zh_label='鸡蛋及蛋制品',
        names=MappingProxyType({
            'zh': '鸡蛋',
            'en': 'Eggs',
            'fr': 'Œufs',
            'ja': '卵',
            'ru': 'Яйца',
            'es': 'Huevos',
            'ko': '달걀',
            'de': 'Eier',
        }),
        direct_keywords_zh=('鸡蛋', '蛋', '鸭蛋', '皮蛋', '咸蛋', '蛋花', '蛋黄', '蛋白', '蛋炒饭', '蛋糕'),
        direct_keywords_en=('egg', 'omelette', 'mayonnaise', 'custard', 'albumen'),
        hidden_sauce_keywords_zh=('蛋黄酱', '沙拉酱', '蛋清上浆', '挂糊'),
        hidden_sauce_note=MappingProxyType({
            'zh': '部分肉片滑炒会用蛋清上浆，面条与沙拉酱也可能含鸡蛋成分。',
            'en': 'Velveted meats often use egg white, and fresh noodles or mayo sauces may contain egg.',
            'fr': 'Les viandes sautées utilisent souvent du blanc d’œuf ; nouilles et mayo peuvent en contenir.',
            'ja': '炒め物の肉の下味に卵白を使う場合があり、麺やマヨネーズにも注意が必要です。',
            'ru': 'Мясо для жарки часто маринуют с яичным белком; лапша и майонез также содержат яйца.',
            'es': 'Muchas carnes salteadas llevan clara de huevo y los fideos o salsas pueden contener huevo.',
            'ko': '볶음 고기 밑간에 달걀흰자가 쓰이거나 면·마요네즈에 달걀이 포함될 수 있습니다.',
            'de': 'Fleisch wird oft mit Eiweiß zart gemacht; auch Nudeln und Mayonnaise enthalten oft Ei.',
        }),
    ),
    AllergenSpec(
        key='milk',
        gb7718_group='GB7718-Dairy',
        zh_label='牛奶及乳制品',
        names=MappingProxyType({
            'zh': '牛奶与乳制品',
            'en': 'Milk & dairy',
            'fr': 'Lait et produits laitiers',
            'ja': '乳・乳製品',
            'ru': 'Молоко и молочные продукты',
            'es': 'Leche y lácteos',
            'ko': '우유 및 유제품',
            'de': 'Milch & Milchprodukte',
        }),
        direct_keywords_zh=('牛奶', '奶', '乳', '奶油', '芝士', '奶酪', '黄油', '酸奶', '奶茶', '芝士奶盖'),
        direct_keywords_en=('milk', 'dairy', 'cream', 'cheese', 'butter', 'yogurt', 'whey', 'casein'),
        hidden_sauce_keywords_zh=('炼乳', '植脂末', '奶精', '淡奶'),
        hidden_sauce_note=MappingProxyType({
            'zh': '港式茶餐厅、奶茶与烘焙甜品常含炼乳、淡奶或乳粉。',
            'en': 'Milk teas, Hong Kong cafés, and pastries frequently use condensed milk or milk powder.',
            'fr': 'Thés au lait et pâtisseries utilisent souvent du lait concentré ou de la poudre de lait.',
            'ja': 'ミルクティーや中華スイーツには練乳・エバミルク・乳成分が多く使われます。',
            'ru': 'В напитках с чаем и выпечке часто используют сгущённое или сухое молоко.',
            'es': 'Los tés con leche y postres suelen llevar leche condensada o leche en polvo.',
            'ko': '밀크티와 디저트에 연유·분유·유크림이 자주 포함됩니다.',
            'de': 'Milchtee und Gebäck enthalten häufig Kondensmilch oder Milchpulver.',
        }),
    ),
    AllergenSpec(
        key='wheat',
        gb7718_group='GB7718-Gluten',
        zh_label='小麦及麸质（含面粉、酱油）',
        names=MappingProxyType({
            'zh': '小麦与麸质',
            'en': 'Wheat & gluten (incl. soy sauce)',
            'fr': 'Blé et gluten (dont sauce soja)',
            'ja': '小麦・グルテン（醤油含む）',
            'ru': 'Пшеница и глютен (вкл. соевый соус)',
            'es': 'Trigo y gluten (incl. salsa de soja)',
            'ko': '밀·글루텐(간장 포함)',
            'de': 'Weizen & Gluten (inkl. Sojasauce)',
        }),
        direct_keywords_zh=('小麦', '面粉', '面条', '饺子', '包子', '馒头', '面筋', '麸质', '面包', '馄饨', '油条'),
        direct_keywords_en=('wheat', 'gluten', 'flour', 'noodle', 'dumpling', 'bread', 'barley', 'rye'),
        hidden_sauce_keywords_zh=('酱油', '生抽', '老抽', '豆瓣酱', '甜面酱', '醋', '料酒'),
        hidden_sauce_note=MappingProxyType({
            'zh': '中餐常规生抽/老抽、甜面酱与豆瓣酱大多以小麦发酵酿造，无麸质人士须重点提醒。',
            'en': 'Standard Chinese soy sauce (生抽/老抽), sweet bean paste, and doubanjiang usually contain wheat.',
            'fr': 'La sauce soja chinoise classique (生抽/老抽) et le doubanjiang contiennent généralement du blé.',
            'ja': '中国の一般的な醤油（生抽・老抽）や豆板醤には小麦が含まれます。',
            'ru': 'Обычный китайский соевый соус (生抽/老抽) и паста доубаньцзян обычно содержат пшеницу.',
            'es': 'La salsa de soja china habitual (生抽/老抽) y el doubanjiang suelen contener trigo.',
            'ko': '중국 일반 간장(生抽·老抽)과 두반장에는 대부분 밀 성분이 포함되어 있습니다.',
            'de': 'Übliche chinesische Sojasauce (生抽/老抽) und Doubanjiang enthalten meist Weizen.',
        }),
    ),
    AllergenSpec(
        key='soy',
        gb7718_group='GB7718-Soy',
        zh_label='大豆及豆制品（含酱油、豆腐）',
        names=MappingProxyType({
            'zh': '大豆与豆制品',
            'en': 'Soy & soy products',
            'fr': 'Soja et dérivés',
            'ja': '大豆・大豆製品',
            'ru': 'Соя и соевые продукты',
            'es': 'Soja y derivados',
            'ko': '대두 및 콩 제품',
            'de': 'Soja & Sojaprodukte',
        }),
        direct_keywords_zh=('大豆', '黄豆', '豆腐', '豆浆', '豆皮', '腐竹', '毛豆', '豆干', '纳豆'),
        direct_keywords_en=('soy', 'soya', 'tofu', 'edamame', 'miso', 'tempeh'),
        hidden_sauce_keywords_zh=('酱油', '生抽', '老抽', '豆瓣酱', '豆豉', '大豆油'),
        hidden_sauce_note=MappingProxyType({
            'zh': '酱油、豆瓣酱、豆豉及部分商用大豆油均源自大豆，点餐前请务必确认。',
            'en': 'Soy sauce, fermented black beans (豆豉), doubanjiang, and soybean oil are widely used.',
            'fr': 'Sauce soja, haricots noirs fermentés (豆豉) et huile de soja sont très courants.',
            'ja': '醤油・豆鼓・豆板醤・大豆油など多くの調味料に大豆が含まれます。',
            'ru': 'Соевый соус, доучи, доубаньцзян и соевое масло широко применяются на кухне.',
            'es': 'La salsa de soja, frijoles fermentados (豆豉) y aceite de soja se usan muy a menudo.',
            'ko': '간장·두반장·두시·대두유 등 많은 중국 양념에 대두 성분이 들어 있습니다.',
            'de': 'Sojasauce, fermentierte Bohnen (豆豉), Doubanjiang und Sojaöl sind weit verbreitet.',
        }),
    ),
    AllergenSpec(
        key='sesame',
        gb7718_group='GB7718-Sesame',
        zh_label='芝麻及芝麻油',
        names=MappingProxyType({
            'zh': '芝麻',
            'en': 'Sesame',
            'fr': 'Sésame',
            'ja': 'ごま',
            'ru': 'Кунжут',
            'es': 'Sésamo',
            'ko': '참깨',
            'de': 'Sesam',
        }),
        direct_keywords_zh=('芝麻', '黑芝麻', '白芝麻', '芝麻酱', '麻酱', '香油', '麻油', '芝麻糊'),
        direct_keywords_en=('sesame', 'tahini', 'sesame oil'),
        hidden_sauce_keywords_zh=('香油', '麻酱', '油碟', '辣椒油'),
        hidden_sauce_note=MappingProxyType({
            'zh': '凉拌菜、火锅油碟与拉面常淋香油（芝麻油）或麻酱，点餐时请提前声明。',
            'en': 'Cold dishes, hotpot dipping oil, and noodles often finish with sesame oil (香油) or sesame paste.',
            'fr': 'Plats froids, fondues et nouilles utilisent souvent l’huile (香油) ou la pâte de sésame.',
            'ja': '冷菜・火鍋のつけダレ・麺類にはごま油（香油）や芝麻醤がよく使われます。',
            'ru': 'В салаты, соусы для хого и лапшу часто добавляют кунжутное масло (香油) или пасту.',
            'es': 'Platos fríos, hotpot y fideos suelen llevar aceite de sésamo (香油) o pasta de sésamo.',
            'ko': '냉채·훠궈 소스·면 요리에 참기름(香油)이나 깨소스가 자주 들어갑니다.',
            'de': 'Kalte Gerichte, Hotpot-Dips und Nudeln enthalten oft Sesamöl (香油) oder Sesampaste.',
        }),
    ),
)

ALLERGENS_BY_KEY: Mapping[str, AllergenSpec] = MappingProxyType({a.key: a for a in GB7718_ALLERGENS})

DIETARY_PREFERENCES: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'no_spicy': MappingProxyType({
        'zh_card': '不要放辣椒，一点辣都不要',
        'zh': '免辣（一点辣都不要）',
        'en': 'No chili / zero spice',
        'fr': 'Sans piment',
        'ja': '唐辛子なし（完全不辣）',
        'ru': 'Совсем без острого',
        'es': 'Nada de picante',
        'ko': '고추 완전 빼기',
        'de': 'Gar kein Chili / nicht scharf',
    }),
    'halal': MappingProxyType({
        'zh_card': '我只吃清真食品，请不要放猪肉、猪油和酒',
        'zh': '清真饮食（不含猪肉、猪油、酒精）',
        'en': 'Halal only (no pork, lard, or alcohol)',
        'fr': 'Halal uniquement (sans porc, saindoux ni alcool)',
        'ja': 'ハラールのみ（豚肉・ラード・酒なし）',
        'ru': 'Только халяль (без свинины, сала и алкоголя)',
        'es': 'Solo halal (sin cerdo, manteca ni alcohol)',
        'ko': '할랄 전용(돼지고기·라드·술 제외)',
        'de': 'Nur Halal (kein Schwein, Schmalz oder Alkohol)',
    }),
    'vegetarian': MappingProxyType({
        'zh_card': '我吃素，请不要放肉类、海鲜、肉汤和猪油',
        'zh': '素食（不含肉类、海鲜、肉汤、猪油）',
        'en': 'Vegetarian (no meat, seafood, meat broth, or lard)',
        'fr': 'Végétarien (sans viande, fruits de mer, bouillon ni saindoux)',
        'ja': 'ベジタリアン（肉・魚介・肉だし・ラードなし）',
        'ru': 'Вегетарианское (без мяса, морепродуктов, мясного бульона и сала)',
        'es': 'Vegetariano (sin carne, mariscos, caldo ni manteca)',
        'ko': '채식(육류·해산물·고기육수·라드 제외)',
        'de': 'Vegetarisch (ohne Fleisch, Meeresfrüchte, Fleischbrühe & Schmalz)',
    }),
    'no_cilantro': MappingProxyType({
        'zh_card': '请不要放香菜',
        'zh': '不要香菜',
        'en': 'No cilantro',
        'fr': 'Sans coriandre',
        'ja': 'パクチー抜き',
        'ru': 'Без кинзы',
        'es': 'Sin cilantro',
        'ko': '고수 빼기',
        'de': 'Ohne Koriander',
    }),
})


def build_allergen_brightface_card(
    allergen_keys: Sequence[str],
    *,
    dietary_keys: Sequence[str] = (),
    locale: str = 'en',
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Generate a pure Simplified Chinese BrightFace allergen/dietary ordering card.

    Hard invariants:
      - `brightface_zh` contains ONLY Simplified Chinese + Chinese punctuation (zero Latin/Kana/Hangul/Cyrillic).
      - Exact single thank-you count (`brightface_zh.count('谢谢') == 1`).
      - Always embeds explicit cross-contamination clause on the Chinese card AND in the 8-lang traveler disclaimer.
    """
    if enforce_switch:
        require_survival_bridge_enabled(env)
    loc = normalize_locale(locale)

    cleaned_allergens: list[AllergenSpec] = []
    seen_a: set[str] = set()
    for raw_key in allergen_keys:
        if not isinstance(raw_key, str):
            raise SurvivalBridgeError('allergen key must be a string')
        key = raw_key.strip().lower()
        assert_zero_pii(key, context='allergen_card.key', forbid_room_number=False)
        if key not in ALLERGENS_BY_KEY:
            raise SurvivalBridgeError(f'unsupported allergen key: {raw_key!r}')
        if key not in seen_a:
            seen_a.add(key)
            cleaned_allergens.append(ALLERGENS_BY_KEY[key])

    cleaned_dietary: list[str] = []
    seen_d: set[str] = set()
    for raw_diet in dietary_keys:
        if not isinstance(raw_diet, str):
            raise SurvivalBridgeError('dietary key must be a string')
        dkey = raw_diet.strip().lower()
        assert_zero_pii(dkey, context='allergen_card.dietary', forbid_room_number=False)
        if dkey not in DIETARY_PREFERENCES:
            raise SurvivalBridgeError(f'unsupported dietary key: {raw_diet!r}')
        if dkey not in seen_d:
            seen_d.add(dkey)
            cleaned_dietary.append(dkey)

    if not cleaned_allergens and not cleaned_dietary:
        raise SurvivalBridgeError('at least one allergen or dietary preference is required')

    zh_lines: list[str] = []
    if cleaned_allergens:
        zh_items = '、'.join(spec.zh_label for spec in cleaned_allergens)
        zh_lines.append(f'您好，我们这桌有人对{zh_items}严重过敏。')
        zh_lines.append('请千万不要放上述食材，包括调料、酱汁、高汤和烹饪用油。')
    else:
        zh_lines.append('您好，请按以下忌口帮我们准备餐食：')

    if cleaned_dietary:
        diet_clauses = '；'.join(DIETARY_PREFERENCES[k]['zh_card'] for k in cleaned_dietary)
        zh_lines.append(f'饮食要求：{diet_clauses}。')

    zh_lines.append('请尽量避免共用炒锅、油锅与餐具；如无法确认或存在交叉污染风险，请提前告诉我们。谢谢！')
    brightface_zh = '\n'.join(zh_lines)
    thank_you_count = brightface_zh.count('谢谢')

    return {
        'schema_version': 'g2c-brightface-allergen-card.v1',
        'locale': loc,
        'brightface_zh': brightface_zh,
        'brightface_lines_zh': zh_lines,
        'thank_you_count': thank_you_count,
        'allergen_keys': [a.key for a in cleaned_allergens],
        'allergen_labels_localized': [a.names[loc] for a in cleaned_allergens],
        'dietary_keys': cleaned_dietary,
        'dietary_labels_localized': [DIETARY_PREFERENCES[k][loc] for k in cleaned_dietary],
        'cross_contamination_disclaimer': CROSS_CONTAMINATION_DISCLAIMER_I18N[loc],
        'allergen_guarantee': False,
        'pure_simplified_chinese_face': True,
    }


# ---------------------------------------------------------------------------
# 2. AI Lens Trio Offline Structured Analysis Contract & Safety Guards
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OTCLabelFieldSpec:
    field_key: str
    zh_headers: tuple[str, ...]
    en_literal_label: str
    localized_label: Mapping[str, str]


# ADR-0018 §2.4: Unverified OTC mode extracts ONLY non-clinical physical packaging marks.
# Hardcoded bilingual drug/active-ingredient mappings and `printed_indications` are strictly prohibited.
OTC_LABEL_FIELDS: tuple[OTCLabelFieldSpec, ...] = (
    OTCLabelFieldSpec(
        field_key='otc_badge',
        zh_headers=('乙类非处方药', '甲类非处方药', '非处方药', 'OTC'),
        en_literal_label='OTC Classification Mark (Red=Class A / Green=Class B)',
        localized_label=MappingProxyType({
            'zh': 'OTC 红/绿分类标识（甲类红标 / 乙类绿标）',
            'en': 'OTC Classification Mark (Red=Class A / Green=Class B)',
            'fr': 'Marquage OTC (Rouge = Classe A / Vert = Classe B)',
            'ja': 'OTC赤・緑区分表示（甲類=赤 / 乙類=緑）',
            'ru': 'Маркировка OTC (красная = класс A / зелёная = класс B)',
            'es': 'Marca OTC (Rojo = Clase A / Verde = Clase B)',
            'ko': 'OTC 적·녹 구분 표시(갑류=적색 / 을류=녹색)',
            'de': 'OTC-Kennzeichnung (Rot = Klasse A / Grün = Klasse B)',
        }),
    ),
    OTCLabelFieldSpec(
        field_key='approval_number',
        zh_headers=('批准文号', '国药准字', '国食健注'),
        en_literal_label='NMPA Approval Code (国药准字)',
        localized_label=MappingProxyType({
            'zh': '国药准字批准文号',
            'en': 'NMPA Approval Code (国药准字)',
            'fr': 'Code d’autorisation NMPA (国药准字)',
            'ja': 'NMPA承認番号（国薬準字）',
            'ru': 'Регистрационный код NMPA (国药准字)',
            'es': 'Código de aprobación NMPA (国药准字)',
            'ko': '중국 NMPA 허가번호(국약준자)',
            'de': 'NMPA-Zulassungscode (国药准字)',
        }),
    ),
    OTCLabelFieldSpec(
        field_key='batch_expiry',
        zh_headers=('生产日期', '有效期', '有效期至', '产品批号', '生产批号', '批号', '贮藏', '储藏'),
        en_literal_label='Manufacture Date, Batch & Expiry / Storage',
        localized_label=MappingProxyType({
            'zh': '生产日期 / 批号 / 有效期与贮藏标识',
            'en': 'Manufacture Date, Batch & Expiry / Storage',
            'fr': 'Date de fabrication, lot, péremption et conservation',
            'ja': '製造日・ロット番号・使用期限・保管表示',
            'ru': 'Дата выпуска, серия, срок годности и хранение',
            'es': 'Fecha de fabricación, lote, caducidad y conservación',
            'ko': '제조일자·제조번호·유효기간 및 보관 표시',
            'de': 'Herstellungsdatum, Charge, Haltbarkeit & Lagerung',
        }),
    ),
    OTCLabelFieldSpec(
        field_key='physical_route_mark',
        zh_headers=('外用', '口服'),
        en_literal_label='Physical Box Mark (External / Oral — Confirm with Pharmacist)',
        localized_label=MappingProxyType({
            'zh': '纯物理通用包装标识（外用 / 口服，具体请询药师）',
            'en': 'Physical Box Mark (External / Oral — Confirm with Pharmacist)',
            'fr': 'Marquage physique (usage externe / voie orale — confirme avec le pharmacien)',
            'ja': '外箱物理表示（外用／経口 — 詳細は薬剤師へ確認）',
            'ru': 'Физическая отметка коробки (наружно / внутрь — уточни у фармацевта)',
            'es': 'Marca física del envase (uso externo / oral — confirma con el farmacéutico)',
            'ko': '포장 물리 표기(외용 / 경구 — 상세 내용은 약사에게 확인)',
            'de': 'Physischer Packungshinweis (äußerlich / oral — in der Apotheke klären)',
        }),
    ),
)

# ADR-0018 §2.4: Strictly non-clinical physical packaging marks ONLY (zero unverified drugs/ingredients).
OTC_PHYSICAL_PACKAGING_MARK_GLOSSARY_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    '乙类非处方药': MappingProxyType({
        'zh': '乙类非处方药（绿色 OTC 物理标识）',
        'en': 'Class B OTC (Green OTC physical badge)',
        'fr': 'OTC Classe B (badge OTC vert)',
        'ja': '乙類OTC医薬品（緑色OTC物理表示）',
        'ru': 'Безрецептурный класс B (зелёный знак OTC)',
        'es': 'OTC Clase B (distintivo físico OTC verde)',
        'ko': '을류 일반의약품 (녹색 OTC 물리 표시)',
        'de': 'OTC Klasse B (grünes OTC-Zeichen)',
    }),
    '甲类非处方药': MappingProxyType({
        'zh': '甲类非处方药（红色 OTC 物理标识）',
        'en': 'Class A OTC (Red OTC physical badge)',
        'fr': 'OTC Classe A (badge OTC rouge)',
        'ja': '甲類OTC医薬品（赤色OTC物理表示）',
        'ru': 'Безрецептурный класс A (красный знак OTC)',
        'es': 'OTC Clase A (distintivo físico OTC rojo)',
        'ko': '갑류 일반의약품 (적색 OTC 물리 표시)',
        'de': 'OTC Klasse A (rotes OTC-Zeichen)',
    }),
    '国药准字': MappingProxyType({
        'zh': '中国药监局药品批准文号物理前缀',
        'en': 'NMPA Drug Approval Prefix',
        'fr': 'Préfixe d’autorisation NMPA',
        'ja': 'NMPA医薬品承認番号の接頭表記',
        'ru': 'Префикс регистрации NMPA',
        'es': 'Prefijo de aprobación NMPA',
        'ko': '중국 NMPA 의약품 허가번호 접두어',
        'de': 'NMPA-Arzneimittelzulassungs-Präfix',
    }),
    '严禁口服': MappingProxyType({
        'zh': '严禁口服（外用物理警示标识，请勿吞服并向药师确认）',
        'en': 'Do NOT swallow (external box warning mark — confirm with pharmacist)',
        'fr': 'Ne PAS avaler (avertissement physique externe — confirme avec le pharmacien)',
        'ja': '飲用・内服厳禁（外用物理警告表示 — 詳細は薬剤師へ確認）',
        'ru': 'НЕ глотать (предупреждение для наружного средства — уточни у фармацевта)',
        'es': 'NO ingerir (advertencia física externa — confirma con el farmacéutico)',
        'ko': '복용 금지 (외용 물리 경고 표시 — 약사에게 확인)',
        'de': 'NICHT einnehmen (äußerlicher Warnhinweis — in der Apotheke klären)',
    }),
    '外用': MappingProxyType({
        'zh': '外用（纯物理包装标识，详情请出示药盒咨询药师）',
        'en': 'External use (physical box mark only — confirm with pharmacist)',
        'fr': 'Usage externe (marquage physique uniquement — confirme avec le pharmacien)',
        'ja': '外用（外箱物理表示のみ — 詳細は薬剤師へ確認）',
        'ru': 'Наружное применение (только отметка на упаковке — уточни у фармацевта)',
        'es': 'Uso externo (marca física del envase — confirma con el farmacéutico)',
        'ko': '외용 (포장 물리 표시 전용 — 상세 내용은 약사에게 확인)',
        'de': 'Äußerliche Anwendung (nur Packungsmerkmal — in der Apotheke klären)',
    }),
    '口服': MappingProxyType({
        'zh': '口服（纯物理包装标识，详情请出示药盒咨询药师）',
        'en': 'Oral box mark (physical box mark only — confirm with pharmacist)',
        'fr': 'Voie orale (marquage physique uniquement — confirme avec le pharmacien)',
        'ja': '経口（外箱物理表示のみ — 詳細は薬剤師へ確認）',
        'ru': 'Внутрь (только отметка на упаковке — уточни у фармацевта)',
        'es': 'Vía oral (marca física del envase — confirma con el farmacéutico)',
        'ko': '경구 (포장 물리 표시 전용 — 상세 내용은 약사에게 확인)',
        'de': 'Orale Kennzeichnung (nur Packungsmerkmal — in der Apotheke klären)',
    }),
    '生产日期': MappingProxyType({
        'zh': '包装印刷生产日期标识',
        'en': 'Manufacture date mark',
        'fr': 'Date de fabrication imprimée',
        'ja': '製造年月日表示',
        'ru': 'Дата изготовления',
        'es': 'Fecha de fabricación impresa',
        'ko': '제조일자 표시',
        'de': 'Herstellungsdatum-Kennzeichnung',
    }),
    '有效期': MappingProxyType({
        'zh': '包装印刷有效期标识',
        'en': 'Expiry date / shelf-life mark',
        'fr': 'Date de péremption / durée de validité',
        'ja': '使用期限表示',
        'ru': 'Срок годности',
        'es': 'Fecha de caducidad / validez',
        'ko': '유효기간 표시',
        'de': 'Haltbarkeits-Kennzeichnung',
    }),
    '批号': MappingProxyType({
        'zh': '包装印刷生产批号标识',
        'en': 'Lot / batch number mark',
        'fr': 'Numéro de lot imprimé',
        'ja': '製造ロット番号表示',
        'ru': 'Номер партии / серии',
        'es': 'Número de lote impreso',
        'ko': '제조번호(로트) 표시',
        'de': 'Chargennummer-Kennzeichnung',
    }),
    '密封保存': MappingProxyType({
        'zh': '密封保存（物理贮藏标识）',
        'en': 'Store tightly sealed',
        'fr': 'Conserver hermétiquement fermé',
        'ja': '密閉して保管',
        'ru': 'Хранить плотно закрытым',
        'es': 'Conservar bien cerrado',
        'ko': '밀봉 보관',
        'de': 'Dicht verschlossen lagern',
    }),
    '避光': MappingProxyType({
        'zh': '避光保存（物理贮藏标识）',
        'en': 'Protect from light',
        'fr': 'À l’abri de la lumière',
        'ja': '遮光して保管',
        'ru': 'Беречь от света',
        'es': 'Proteger de la luz',
        'ko': '차광 보관',
        'de': 'Vor Licht schützen',
    }),
    '阴凉干燥处': MappingProxyType({
        'zh': '阴凉干燥处存放（物理贮藏标识）',
        'en': 'Cool, dry place',
        'fr': 'Endroit frais et sec',
        'ja': '冷暗所の乾燥した場所に保管',
        'ru': 'В прохладном сухом месте',
        'es': 'Lugar fresco y seco',
        'ko': '서늘하고 건조한 곳 보관',
        'de': 'Kühl und trocken lagern',
    }),
})

_OTC_NMPA_CODE_EXTRACT_RE = re.compile(r'(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})')
_OTC_MFG_DATE_EXTRACT_RE = re.compile(r'生产日期\s*[:：]?\s*[0-9]{4}(?:[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?)?')
_OTC_EXPIRY_EXTRACT_RE = re.compile(
    r'有效期(?:至)?\s*[:：]?\s*(?:[0-9]{4}[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?|[0-9]{1,3}\s*(?:个月|月|年|天))'
)
_OTC_BATCH_EXTRACT_RE = re.compile(r'(?:产品|生产)?批号\s*[:：]?\s*[A-Za-z0-9._-]{2,24}')
_OTC_WORD_RE = re.compile(r'(?i)\bOTC\b')
_OTC_NEGATED_ORAL_RE = re.compile(
    r'(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|[勿禁忌不非])'
    r'[\s:：、,/，]*'
    r'(?:(?:用于|供|内服|吞服|食用|饮用|直接)[\s或及与、,/，]*)*'
    r'(?:口服|内服|吞服)'
)
_OTC_NEGATED_EXTERNAL_RE = re.compile(
    r'(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|[勿禁忌不非])'
    r'[\s:：、,/，]*'
    r'(?:(?:用于|供|涂抹|外敷|直接)[\s或及与、,/，]*)*'
    r'外用'
)


@dataclass(frozen=True)
class TradeAnchorSpec:
    anchor_id: str
    zh_name: str
    keywords: tuple[str, ...]
    title: Mapping[str, str]
    retail_band_cny: tuple[int, int]
    wholesale_band_cny: tuple[int, int]
    quality_checkpoints: Mapping[str, str]
    bargain_card_zh: str


LEGITIMATE_TRADE_ANCHORS: tuple[TradeAnchorSpec, ...] = (
    TradeAnchorSpec(
        anchor_id='hangzhou_silk_scarf',
        zh_name='杭州真丝围巾（正规国货/无标桑蚕丝）',
        keywords=('丝绸', '真丝', '围巾', '桑蚕丝', 'silk', 'scarf'),
        title=MappingProxyType({
            'zh': '正规桑蚕丝围巾',
            'en': 'Legitimate Mulberry Silk Scarf',
            'fr': 'Foulard en soie de mûrier (authentique)',
            'ja': '正規シルク（桑蚕糸）スカーフ',
            'ru': 'Шарф из натурального шёлка (легальный)',
            'es': 'Pañuelo de seda de morera legítimo',
            'ko': '정품 뽕나무 실크 스카프',
            'de': 'Echter Maulbeerseiden-Schal (regulär)',
        }),
        retail_band_cny=(120, 380),
        wholesale_band_cny=(70, 180),
        quality_checkpoints=MappingProxyType({
            'zh': '查水洗标「100% 桑蚕丝」与正规厂名厂址，拒绝任何仿冒大牌印花。',
            'en': 'Check sewn care tag for "100% Mulberry Silk (100% 桑蚕丝)" and maker label; avoid branded knockoffs.',
            'fr': 'Vérifie l’étiquette « 100% 桑蚕丝 » et le fabricant ; refuse toute imitation de marque.',
            'ja': 'タグの「100% 桑蚕丝」表記と正規メーカー名を確認し、模倣柄は避けてください。',
            'ru': 'Проверь ярлык «100% 桑蚕丝» и производителя; избегай копий брендов.',
            'es': 'Revisa la etiqueta «100% 桑蚕丝» y el fabricante; evita imitaciones de marca.',
            'ko': '라벨의 ‘100% 桑蚕丝’ 표기와 제조사 정보를 확인하고 브랜드 모조품은 피하세요.',
            'de': 'Prüfe das Etikett „100% 桑蚕丝“ und Herstellerangaben; keine Marken-Imitate kaufen.',
        }),
        bargain_card_zh='您好，请问这款正规桑蚕丝围巾如果买两件，实价最低可以多少？能开正规收据或发票吗？谢谢！',
    ),
    TradeAnchorSpec(
        anchor_id='porcelain_tea_set',
        zh_name='景德镇手工陶瓷旅行茶具',
        keywords=('陶瓷', '茶具', '瓷器', '盖碗', '茶杯', 'tea set', 'porcelain', 'ceramic'),
        title=MappingProxyType({
            'zh': '景德镇陶瓷旅行茶具',
            'en': 'Jingdezhen Ceramic Travel Tea Set',
            'fr': 'Service à thé de voyage en porcelaine',
            'ja': '景徳鎮 携帯用磁器茶器セット',
            'ru': 'Дорожный фарфоровый чайный набор (Цзиндэчжэнь)',
            'es': 'Juego de té de porcelana de viaje',
            'ko': '징더전 도자기 여행용 다기 세트',
            'de': 'Jingdezhen-Porzellan-Reiseteeset',
        }),
        retail_band_cny=(150, 480),
        wholesale_band_cny=(80, 240),
        quality_checkpoints=MappingProxyType({
            'zh': '检查釉面无气泡裂纹、壶嘴断水利落，并确认防震气泡膜打包。',
            'en': 'Inspect glaze for cracks, test spout pour, and confirm foam-padded travel box packaging.',
            'fr': 'Vérifie l’émail sans fissure et l’emballage antichoc de voyage.',
            'ja': '釉薬のひび割れや注ぎ口、持ち帰り用の緩衝材梱包を確認してください。',
            'ru': 'Проверь глазурь на трещины и наличие ударопрочной упаковки.',
            'es': 'Comprueba el esmalte sin grietas y el estuche acolchado para viaje.',
            'ko': '유약 균열 여부와 여행용 완충 포장이 포함되어 있는지 확인하세요.',
            'de': 'Prüfe Glasur auf Risse und achte auf bruchsichere Reiseverpackung.',
        }),
        bargain_card_zh='您好，这套旅行茶具含防震包装的话，请问诚心买一套最低实价是多少？谢谢！',
    ),
    TradeAnchorSpec(
        anchor_id='loose_leaf_tea',
        zh_name='产地散装茗茶（龙井/铁观音/普洱正规罐装）',
        keywords=('茶叶', '龙井', '普洱', '铁观音', '乌龙', '绿茶', 'tea', 'longjing', 'oolong', 'puer'),
        title=MappingProxyType({
            'zh': '正规产地茶叶（50g–100g 罐装）',
            'en': 'Regional Loose-Leaf Tea (50g–100g Tin)',
            'fr': 'Thé en feuilles d’origine (boîte 50–100 g)',
            'ja': '中国産地茶葉（50〜100g 正規缶）',
            'ru': 'Листовой чай регионального происхождения (50–100 г)',
            'es': 'Té en hojas regional (lata de 50–100 g)',
            'ko': '중국 산지 잎차(50~100g 정품 캔)',
            'de': 'Regionaler loser Tee (50–100 g Dose)',
        }),
        retail_band_cny=(80, 260),
        wholesale_band_cny=(45, 140),
        quality_checkpoints=MappingProxyType({
            'zh': '先问清按「克/两/斤」计价与密封保质期，避免不明来历的“天价老茶”。',
            'en': 'Always confirm unit weight (50g / 500g) and seal/production date before weighing.',
            'fr': 'Confirme toujours l’unité de poids (50 g / 500 g) et la date avant la pesée.',
            'ja': '計量前に必ず単位（50g／500g）と製造日・密封状態を確認してください。',
            'ru': 'Перед взвешиванием уточняй единицу цены (50 г или 500 г) и дату фасовки.',
            'es': 'Confirma siempre el precio por peso (50 g / 500 g) y la fecha antes de pesar.',
            'ko': '계량 전에 반드시 50g/500g 기준 가격과 제조일·밀봉 여부를 확인하세요.',
            'de': 'Vor dem Abwiegen immer Gewichtseinheit (50 g / 500 g) und Abfülldatum klären.',
        }),
        bargain_card_zh='您好，请先告诉我这款茶叶每五十克的明确单价和生产日期，我先买一小罐试试。谢谢！',
    ),
    TradeAnchorSpec(
        anchor_id='ccc_electronics_accessory',
        zh_name='3C 认证正规数码配件（数据线/氮化镓充电头）',
        keywords=('充电器', '数据线', '氮化镓', '充电宝', '3c', 'ccc', 'charger', 'cable', 'powerbank', 'adapter'),
        title=MappingProxyType({
            'zh': '3C 认证正规数码配件',
            'en': '3C-Certified Compliant Electronics Accessory',
            'fr': 'Accessoire électronique certifié 3C',
            'ja': '3C認証 正規デジタルアクセサリ',
            'ru': 'Сертифицированный аксессуар 3C (легальный)',
            'es': 'Accesorio electrónico certificado 3C',
            'ko': '3C 인증 정품 디지털 액세서리',
            'de': '3C-zertifiziertes Elektronikzubehör',
        }),
        retail_band_cny=(59, 199),
        wholesale_band_cny=(30, 110),
        quality_checkpoints=MappingProxyType({
            'zh': '机身与包装须有清晰 CCC（3C）标志；充电宝国内登机须 ≤100Wh，严禁仿牌配件。',
            'en': 'Verify crisp CCC (3C) mark on body & box (power banks ≤100Wh for China domestic flights); zero fakes.',
            'fr': 'Vérifie le marquage CCC (3C) net sur l’appareil (≤100 Wh en vol intérieur) ; zéro contrefaçon.',
            'ja': '本体と箱の鮮明なCCC（3C）マークを確認（モバイルバッテリーは100Wh以下）。模倣品不可。',
            'ru': 'Проверь чёткую маркировку CCC (3C) на корпусе (пауэрбанк ≤100 Вт·ч); без подделок.',
            'es': 'Verifica marca CCC (3C) clara en carcasa y caja (baterías ≤100 Wh en vuelos internos).',
            'ko': '본체와 박스의 선명한 CCC(3C) 마크를 확인하세요(보조배터리 국내선 100Wh 이하).',
            'de': 'Deutliches CCC-(3C)-Zeichen prüfen (Powerbanks ≤100 Wh auf Inlandsflügen); keine Fälschungen.',
        }),
        bargain_card_zh='您好，我要正规品牌带清晰 3C 认证标志的配件，请给我标注含税实价。谢谢！',
    ),
    TradeAnchorSpec(
        anchor_id='unbranded_canvas_luggage',
        zh_name='正规无标/国货帆布包与登机箱',
        keywords=('帆布包', '行李箱', '登机箱', '双肩包', '文创', 'luggage', 'suitcase', 'backpack', 'tote'),
        title=MappingProxyType({
            'zh': '正规无标/国货箱包与文创袋',
            'en': 'Unbranded / Local-Brand Carry-On & Canvas Bag',
            'fr': 'Valise cabine / sac toile sans contrefaçon',
            'ja': 'ノーブランド・中国正規ブランドのバッグ／スーツケース',
            'ru': 'Чемодан или холщовая сумка локального бренда',
            'es': 'Maleta de cabina o bolso de marca local legítima',
            'ko': '노브랜드·로컬 정품 캐리어 및 캔버스백',
            'de': 'Markenfreier oder lokaler Kabinenkoffer / Canvas-Beutel',
        }),
        retail_band_cny=(180, 520),
        wholesale_band_cny=(95, 290),
        quality_checkpoints=MappingProxyType({
            'zh': '只看无侵权商标的国货或无标实用箱包，检查拉链顺滑度与万向轮质保。',
            'en': 'Choose unbranded or legitimate local labels only; test zippers, TSA lock, and caster wheels.',
            'fr': 'Choisis uniquement des marques locales légitimes ou sans logo ; teste fermetures et roulettes.',
            'ja': '知的財産権を侵害しない無地・正規ブランドのみ選び、ジッパーと車輪を確認。',
            'ru': 'Выбирай только модели без чужих логотипов; проверь молнии и колёсики.',
            'es': 'Elige solo marcas locales legítimas o sin logotipo; revisa cremalleras y ruedas.',
            'ko': '타사 로고 도용 없는 로컬 정품·무지 제품만 고르고 지퍼·바퀴를 점검하세요.',
            'de': 'Nur markenfreie oder legale lokale Produkte wählen; Reißverschlüsse und Rollen testen.',
        }),
        bargain_card_zh='您好，我只要正规无标或自有品牌箱包，请报一个直接成交的实价并附保修凭证。谢谢！',
    ),
)


def analyze_menu_ingredients(
    ocr_text: str,
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """AI Lens Trio Mode 1: Pure offline NFKC/Cf-normalized GB 7718 allergen & hidden-sauce highlighter."""
    if enforce_switch:
        require_ai_lens_trio_enabled(env)
    if not isinstance(ocr_text, str) or not ocr_text.strip():
        raise SurvivalBridgeError('ocr_text is required')
    assert_zero_pii(ocr_text, context='ai_lens.menu_ingredients', forbid_room_number=False, allow_nmpa_and_ean13=True)
    normalized = normalize_for_security_scan(ocr_text)
    loc = normalize_locale(locale)
    lowered = normalized.lower()

    findings: list[dict[str, Any]] = []
    for spec in GB7718_ALLERGENS:
        direct_hits = [kw for kw in spec.direct_keywords_zh if kw in normalized]
        direct_hits.extend(kw for kw in spec.direct_keywords_en if kw in lowered)
        hidden_hits = [kw for kw in spec.hidden_sauce_keywords_zh if kw in normalized]
        if direct_hits or hidden_hits:
            findings.append({
                'allergen_key': spec.key,
                'gb7718_group': spec.gb7718_group,
                'name': spec.names[loc],
                'name_zh': spec.zh_label,
                'direct_matches': direct_hits,
                'hidden_sauce_matches': hidden_hits,
                'hidden_sauce_note': spec.hidden_sauce_note[loc],
                'risk_level': 'high' if direct_hits else 'hidden_sauce_warning',
            })

    return {
        'schema_version': 'g2c-ai-lens-menu.v1',
        'mode': 'menu_ingredients',
        'locale': loc,
        'gb7718_standard': 'GB 7718',
        'detected_allergen_count': len(findings),
        'detected_allergens': findings,
        'cross_contamination_disclaimer': CROSS_CONTAMINATION_DISCLAIMER_I18N[loc],
        'allergen_guarantee': False,
        'offline_only': True,
    }


def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in items:
        clean = raw.strip()
        if clean and clean not in seen:
            seen.add(clean)
            ordered.append(clean)
    return ordered


def _resolve_pharmacist_verified_medication(
    verified_medication_record: MedicationRecord | VerifiedMedicationView | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """ADR-0018 §2.4 fail-closed gate: expose bilingual medication data ONLY for verified pharmacist records."""
    if verified_medication_record is None:
        return None
    if isinstance(verified_medication_record, VerifiedMedicationView):
        if now is not None:
            current = now.astimezone(timezone.utc) if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
            if verified_medication_record.verified_at.astimezone(timezone.utc) > current:
                raise MedicationNotVerifiedError('verified_at cannot be in the future')
        return verified_medication_record.to_dict()
    if isinstance(verified_medication_record, MedicationRecord):
        assert_medication_verified(verified_medication_record, now=now)
        gated = gate_verified_medication(verified_medication_record, now=now)
        if gated is None:
            raise MedicationNotVerifiedError('medication entry is not pharmacist-verified; access refused (fail-closed)')
        return gated.to_dict()
    raise MedicationNotVerifiedError(
        'verified_medication_record must be a pharmacist-verified MedicationRecord or VerifiedMedicationView'
    )


def analyze_otc_packaging(
    ocr_text: str,
    locale: str = 'en',
    *,
    verified_medication_record: MedicationRecord | VerifiedMedicationView | None = None,
    now: datetime | None = None,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """AI Lens Trio Mode 2: ADR-0018 §2.4 pharmacist-gated OTC physical packaging mark scanner.

    In default unverified mode (`verified_medication_record=None`, strictly fail-closed):
      - Extracts ONLY non-clinical physical packaging marks (OTC red/green badge, NMPA `国药准字` approval code,
        manufacture date / lot / expiry / storage, and physical route mark `外用` / `口服`).
      - NEVER outputs unverified bilingual drug/active-ingredient mappings or `printed_indications`.
      - Mandatorily attaches the non-clinical physical-marks-only warning and a pure Simplified Chinese
        BrightFace card to hand directly to a licensed pharmacist (`谢谢` count == 1).
    """
    if enforce_switch:
        require_ai_lens_trio_enabled(env)
    if not isinstance(ocr_text, str) or not ocr_text.strip():
        raise SurvivalBridgeError('ocr_text is required')
    assert_zero_pii(ocr_text, context='ai_lens.otc_packaging', forbid_room_number=False, allow_nmpa_and_ean13=True)

    normalized = normalize_for_security_scan(ocr_text)
    # Fail closed if caller tries to inject clinical diagnosis, prescription, dosage, or cure wording.
    medical_check_target = _strip_exempt_tokens(normalized, allow_nmpa_and_ean13=True)
    try:
        assert_no_medical_redline(medical_check_target, context='ai_lens.otc_packaging')
    except MedicalRedlineError as exc:
        raise SurvivalComplianceError('otc_clinical_or_dosage_prohibited') from exc
    if _OTC_CLINICAL_FORBIDDEN_RE.search(normalized):
        raise SurvivalComplianceError('otc_clinical_or_dosage_prohibited')

    verified_med_dict = _resolve_pharmacist_verified_medication(verified_medication_record, now=now)
    loc = normalize_locale(locale)

    badge_marks: list[str] = []
    if '甲类非处方药' in normalized:
        badge_marks.append('甲类非处方药（红标 OTC）')
    if '乙类非处方药' in normalized:
        badge_marks.append('乙类非处方药（绿标 OTC）')
    if not badge_marks and ('非处方药' in normalized or _OTC_WORD_RE.search(normalized)):
        badge_marks.append('非处方药（OTC）')

    nmpa_approval_codes = _dedupe_preserve_order([
        re.sub(r'\s+', '', m.group(0))
        for m in _OTC_NMPA_CODE_EXTRACT_RE.finditer(normalized)
    ])

    batch_expiry_marks = _dedupe_preserve_order([
        *[m.group(0) for m in _OTC_MFG_DATE_EXTRACT_RE.finditer(normalized)],
        *[m.group(0) for m in _OTC_BATCH_EXTRACT_RE.finditer(normalized)],
        *[m.group(0) for m in _OTC_EXPIRY_EXTRACT_RE.finditer(normalized)],
        *[kw for kw in ('密封保存', '避光', '阴凉干燥处') if kw in normalized],
    ])

    has_do_not_swallow = bool(_OTC_NEGATED_ORAL_RE.search(normalized))
    has_negated_external = bool(_OTC_NEGATED_EXTERNAL_RE.search(normalized))
    oral_scrubbed = _OTC_NEGATED_ORAL_RE.sub(' ', normalized)
    external_scrubbed = _OTC_NEGATED_EXTERNAL_RE.sub(' ', normalized)
    # Fail-safe: any negated-oral warning on the box strictly suppresses positive `口服`.
    has_positive_oral = (not has_do_not_swallow) and ('口服' in oral_scrubbed)
    has_positive_external = (not has_negated_external) and ('外用' in external_scrubbed)

    route_marks: list[str] = []
    if has_do_not_swallow:
        route_marks.append('严禁口服')
    if has_positive_external:
        route_marks.append('外用')
    if has_positive_oral:
        route_marks.append('口服')

    extracted_by_key: dict[str, list[str]] = {
        'otc_badge': badge_marks,
        'approval_number': nmpa_approval_codes,
        'batch_expiry': batch_expiry_marks,
        'physical_route_mark': route_marks,
    }
    extracted_sections: list[dict[str, Any]] = []
    for spec in OTC_LABEL_FIELDS:
        matched_marks = extracted_by_key.get(spec.field_key, [])
        if matched_marks:
            extracted_sections.append({
                'field_key': spec.field_key,
                'label': spec.localized_label[loc],
                'label_en': spec.en_literal_label,
                'matched_marks': matched_marks,
            })

    def _matches_physical_mark(zh_term: str) -> bool:
        if zh_term == '严禁口服':
            return has_do_not_swallow
        if zh_term == '口服':
            return has_positive_oral
        if zh_term == '外用':
            return has_positive_external
        return zh_term in normalized

    physical_mark_hits = [
        {
            'zh': zh_term,
            'en_literal': localized_map['en'],
            'localized': localized_map[loc],
        }
        for zh_term, localized_map in OTC_PHYSICAL_PACKAGING_MARK_GLOSSARY_I18N.items()
        if _matches_physical_mark(zh_term)
    ]

    result = {
        'schema_version': 'g2c-ai-lens-otc.v2',
        'mode': 'otc_packaging',
        'locale': loc,
        'is_physical_mark_scan_only': verified_med_dict is None,
        'pharmacist_verification_required': verified_med_dict is None,
        'pharmacist_review_status': 'verified' if verified_med_dict is not None else 'unverified_physical_marks_only',
        'bilingual_medication_enabled': verified_med_dict is not None,
        'pharmacist_verified_medication': verified_med_dict,
        'is_clinical_diagnosis': False,
        'is_dosage_advice': False,
        'emergency_number': '120',
        'non_clinical_warning_zh': OTC_NON_CLINICAL_WARNING_ZH,
        'non_clinical_warning': OTC_NON_CLINICAL_WARNING_I18N[loc],
        'pharmacist_show_card_zh': OTC_PHARMACIST_BRIGHTFACE_CARD_ZH,
        'pharmacist_show_card_thank_you_count': OTC_PHARMACIST_BRIGHTFACE_CARD_ZH.count('谢谢'),
        'pharmacist_show_card_prompt': OTC_PHARMACIST_SHOW_CARD_PROMPT_I18N[loc],
        'nmpa_approval_codes': nmpa_approval_codes,
        'extracted_sections': extracted_sections,
        'physical_mark_hits': physical_mark_hits,
        'offline_only': True,
    }
    assert_no_medical_redline(
        {
            'extracted_sections': [
                {
                    **sec,
                    'matched_marks': [
                        _strip_exempt_tokens(mk, allow_nmpa_and_ean13=True)
                        for mk in sec['matched_marks']
                    ],
                }
                for sec in extracted_sections
            ],
            'physical_mark_hits': physical_mark_hits,
        },
        context='ai_lens.otc_packaging.output',
    )
    return result


def analyze_trade_bargain_anchor(
    query_or_ocr_text: str,
    locale: str = 'en',
    *,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """AI Lens Trio Mode 3: Legitimate specialty & trade reference price anchors (zero counterfeit / zero kickback)."""
    if enforce_switch:
        require_ai_lens_trio_enabled(env)
    if not isinstance(query_or_ocr_text, str) or not query_or_ocr_text.strip():
        raise SurvivalBridgeError('query_or_ocr_text is required')
    assert_zero_pii(query_or_ocr_text, context='ai_lens.trade_bargain_anchor', forbid_room_number=False, allow_nmpa_and_ean13=True)
    assert_legitimate_goods_only(query_or_ocr_text, context='ai_lens.trade_bargain_anchor')

    normalized = normalize_for_security_scan(query_or_ocr_text)
    loc = normalize_locale(locale)
    lowered = normalized.lower()

    matched_anchors = [
        anchor for anchor in LEGITIMATE_TRADE_ANCHORS
        if any(kw in lowered or kw in normalized for kw in anchor.keywords)
    ]
    selected = matched_anchors if matched_anchors else list(LEGITIMATE_TRADE_ANCHORS)

    return {
        'schema_version': 'g2c-ai-lens-trade-anchor.v1',
        'mode': 'trade_bargain_anchor',
        'locale': loc,
        'counterfeit_excluded': True,
        'kickback_commission_excluded': True,
        'legitimate_goods_only': True,
        'matched_directly': bool(matched_anchors),
        'anchors': [
            {
                'anchor_id': a.anchor_id,
                'title': a.title[loc],
                'zh_name': a.zh_name,
                'retail_band_cny': list(a.retail_band_cny),
                'wholesale_band_cny': list(a.wholesale_band_cny),
                'quality_checkpoints': a.quality_checkpoints[loc],
                'bargain_card_zh': a.bargain_card_zh,
                'bargain_card_thank_you_count': a.bargain_card_zh.count('谢谢'),
            }
            for a in selected
        ],
        'disclaimer': TRADE_ANCHOR_DISCLAIMER_I18N[loc],
        'offline_only': True,
    }


def analyze_ai_lens_trio(
    mode: LensTrioMode,
    text: str,
    locale: str = 'en',
    *,
    verified_medication_record: MedicationRecord | VerifiedMedicationView | None = None,
    now: datetime | None = None,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Unified offline structured contract for the 3-mode AI Lens Trio workbench."""
    if mode not in LENS_TRIO_MODES:
        raise SurvivalBridgeError(f'unsupported ai lens trio mode: {mode!r}')
    if mode == 'menu_ingredients':
        return analyze_menu_ingredients(text, locale=locale, enforce_switch=enforce_switch, env=env)
    if mode == 'otc_packaging':
        return analyze_otc_packaging(
            text,
            locale=locale,
            verified_medication_record=verified_medication_record,
            now=now,
            enforce_switch=enforce_switch,
            env=env,
        )
    return analyze_trade_bargain_anchor(text, locale=locale, enforce_switch=enforce_switch, env=env)


# ---------------------------------------------------------------------------
# 3. $9.99 English Business Travel Expense Pack Encapsulation (Concur/Expensify)
# ---------------------------------------------------------------------------

def build_expense_pack_offer_catalog(
    *,
    surface: str = 'ios_native',
    locale: str = 'en',
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Channel-isolated catalog metadata for the English Business Travel Expense Pack.

    Apple 3.1.1 strict isolation:
      - iOS surfaces NEVER expose unconfigured StoreKit SKUs, web checkout rails, or hardcoded Web `$9.99` prices.
      - Web surfaces settle under HK legal entity with explicit USD $9.99 display pricing.
    """
    loc = normalize_locale(locale)
    ios_mode = is_ios_surface(surface)
    enabled = is_expense_pack_commercial_enabled(env)

    payload: dict[str, Any] = {
        'schema_version': 'g2c-expense-pack-catalog.v1',
        'sku': EXPENSE_PACK_SKU,
        'enabled': enabled,
        'switch_name': SWITCH_EXPENSE_PACK_ENABLED,
        'surface': normalize_surface(surface) or 'ios_native',
        'locale': loc,
        'title': EXPENSE_PACK_UI_COPY_I18N['title'][loc],
        'non_tax_notice': EXPENSE_PACK_UI_COPY_I18N['non_tax_notice'][loc],
        'channel': 'apple_iap' if ios_mode else 'web_checkout',
        'legal_entity': 'CN_GZ' if ios_mode else 'HK',
        'apple_3_1_1_isolated': True,
        'supported_formats': ['concur_csv', 'expensify_csv', 'json', 'plain_text', 'printable_html'],
        'invoice_categories': {
            cat: INVOICE_CATEGORY_I18N[cat][loc]
            for cat in sorted(INVOICE_CATEGORIES)
        },
        'privacy_attestation': {
            'zero_pii_written': True,
            'csv_formula_injection_protected': True,
            'auto_imports_personal_wallet_statements': False,
        },
    }
    if ios_mode:
        payload['storekit_configured'] = False
        payload['pricing_source'] = 'storekit_runtime_only'
        assert_no_ios_steering(surface, f"{payload['title']} {payload['non_tax_notice']}")
    else:
        payload['price_usd_minor'] = EXPENSE_PACK_PRICE_USD_MINOR
        payload['price_display_usd'] = '$9.99'
        payload['currency'] = 'USD'
        payload['supported_web_rails'] = ['airwallex_hk', 'stripe_hk']
    return payload


def build_travel_expense_pack(
    entries: Sequence[WalletExpenseEntry],
    *,
    trip_title: str = 'China Business Trip',
    target_currency: str = 'USD',
    surface: str = 'ios_native',
    locale: str = 'en',
    default_fx_rate_cny_to_target: Decimal = Decimal('0.1389'),
    enforce_switch: bool = True,
    env: Mapping[str, str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Encapsulated Concur/Expensify business travel expense pack generator.

    Enforces:
      - Fail-closed switch check (`CJ_COMMERCE_ENABLED=on` & `CJ_COMMERCE_EXPENSE_PACK_ENABLED=on`)
        whenever `enforce_switch=True`.
      - Strict zero PII (PRC ID, passport, bank card/BIN, phone, email, WeChat ID, room number).
      - OWASP CSV Formula Injection neutralization (`=`, `+`, `-`, `@`, `\\t`, `\\r`, `\\n`, `Cf`, `Cc`, `\\u2028`, `\\u2029`).
      - Apple 3.1.1 anti-steering across `trip_title` AND all entry fields on iOS surfaces.
      - Full 8-language localized invoice category metadata + non-tax summary notice.
    """
    if enforce_switch:
        require_expense_pack_enabled(env)
    loc = normalize_locale(locale)
    assert_zero_pii(trip_title, context='survival_expense_pack.trip_title', forbid_room_number=True)
    assert_no_ios_steering(surface, trip_title)
    if is_ios_surface(surface):
        for entry in entries:
            for field_val in (
                entry.merchant_en,
                entry.merchant_zh,
                entry.city,
                entry.memo,
                entry.fx_reference_note,
                entry.receipt_ref,
            ):
                if field_val:
                    assert_no_ios_steering(surface, field_val)

    pack: BusinessExpensePack = generate_business_expense_pack(
        entries,
        trip_title=trip_title,
        target_currency=target_currency,
        default_fx_rate_cny_to_target=default_fx_rate_cny_to_target,
        now=now,
    )
    response = pack.to_response_dict()
    response['locale'] = loc
    response['surface'] = normalize_surface(surface) or 'ios_native'
    response['localized_title'] = EXPENSE_PACK_UI_COPY_I18N['title'][loc]
    response['localized_non_tax_notice'] = EXPENSE_PACK_UI_COPY_I18N['non_tax_notice'][loc]
    response['disclaimer_en'] = EXPENSE_PACK_NON_TAX_DISCLAIMER_EN
    response['apple_3_1_1_isolated'] = True
    response['invoice_category_labels'] = {
        cat: INVOICE_CATEGORY_I18N[cat][loc]
        for cat in sorted(INVOICE_CATEGORIES)
    }
    response['privacy_attestation'] = {
        'zero_pii_written': True,
        'csv_formula_injection_protected': True,
        'stores_personal_id_or_bank_card': False,
    }
    if is_ios_surface(surface):
        response.pop('price_usd_minor', None)
        response.pop('price_usd_formatted', None)
        exports_block = response.get('exports')
        if isinstance(exports_block, dict):
            json_export = exports_block.get('json')
            if isinstance(json_export, dict):
                json_export.pop('price_usd_minor', None)
                json_export.pop('price_usd_formatted', None)
        assert_no_ios_steering(surface, response['localized_title'])
        assert_no_ios_steering(surface, response['localized_non_tax_notice'])
    return response


__all__ = [
    'ALLERGENS_BY_KEY',
    'CROSS_CONTAMINATION_DISCLAIMER_I18N',
    'DIETARY_PREFERENCES',
    'EXPENSE_PACK_PRICE_USD_MINOR',
    'EXPENSE_PACK_SKU',
    'EXPENSE_PACK_UI_COPY_I18N',
    'GB7718_ALLERGENS',
    'INVOICE_CATEGORIES',
    'INVOICE_CATEGORY_I18N',
    'IOS_STEERING_FORBIDDEN_TERMS',
    'LEGITIMATE_TRADE_ANCHORS',
    'LENS_TRIO_MODES',
    'OTC_LABEL_FIELDS',
    'OTC_NON_CLINICAL_WARNING_I18N',
    'OTC_NON_CLINICAL_WARNING_ZH',
    'OTC_PHARMACIST_BRIGHTFACE_CARD_ZH',
    'OTC_PHARMACIST_SHOW_CARD_PROMPT_I18N',
    'OTC_PHYSICAL_PACKAGING_MARK_GLOSSARY_I18N',
    'SUPPORTED_SURVIVAL_LOCALES',
    'SWITCH_AI_LENS_TRIO_ENABLED',
    'SWITCH_EXPENSE_PACK_ENABLED',
    'SWITCH_SURVIVAL_BRIDGE_ENABLED',
    'TABLE_QR_GLOSSARY',
    'TRADE_ANCHOR_DISCLAIMER_I18N',
    'AllergenSpec',
    'ExpenseReceiptError',
    'InvoiceCategory',
    'LensTrioMode',
    'MedicationNotVerifiedError',
    'MedicationRecord',
    'OTCLabelFieldSpec',
    'SurvivalBridgeDisabledError',
    'SurvivalBridgeError',
    'SurvivalComplianceError',
    'TableQRGlossaryItem',
    'TradeAnchorSpec',
    'VerifiedMedicationView',
    'WalletExpenseEntry',
    'analyze_ai_lens_trio',
    'analyze_menu_ingredients',
    'analyze_otc_packaging',
    'analyze_trade_bargain_anchor',
    'assert_legitimate_goods_only',
    'assert_no_ios_steering',
    'assert_zero_pii',
    'build_allergen_brightface_card',
    'build_expense_pack_offer_catalog',
    'build_travel_expense_pack',
    'is_ai_lens_trio_enabled',
    'is_expense_pack_commercial_enabled',
    'is_ios_surface',
    'is_survival_bridge_enabled',
    'list_table_qr_glossary',
    'match_table_qr_screenshot_terms',
    'normalize_locale',
    'normalize_surface',
    'require_ai_lens_trio_enabled',
    'require_expense_pack_enabled',
    'require_survival_bridge_enabled',
]
