"""Live Lens 30fps Backend Enhancement Pipeline (`/v1/tools/lens/enhance`).

Build 114-C (#2969) security, privacy, and medical redline invariants:
  1. **Fail-Closed Master Switch**: Requires ``CJ_VOICE_LENS_2_ENABLED=1`` / ``on`` (default ``0``).
  2. **Client Privacy Gate Attestation + Server-Side Defense-in-Depth**:
     - Requires explicit ``client_privacy_gate`` attestation (ROI crop applied, EXIF/GPS stripped,
       face detection ran with block threshold <= 0.35, passport MRZ/CN-ID/PAN/plate blocked,
       user allergens never uploaded).
     - Rejects any request payload containing user allergen/medical profile fields (privacy split).
     - Runs ``lio_harness.visual.sanitize_screen_ocr`` + ``pii_guard.assert_no_sensitive_data`` +
       Chinese license plate (7-char standard & 8-char NEV), ICAO 9303 MRZ, and binary JPEG
       EXIF/GPS APP1 segment inspection!
  3. **Dual-Path Ultra-Low-Cost Routing**:
     - ``ocr_confidence >= 0.82`` -> OCR-first text-only fast path (~$0.00018/call, LRU cached).
     - ``ocr_confidence < 0.82`` -> Cropped ROI visual path (~$0.00055/call, via ``ProviderKeyPool``).
  4. **Menu & Ingredient Scene**:
     - Extracts all 5 objective neutral hidden-charge categories (``tea_cover_fee``,
       ``tableware_tissue_fee``, ``hotpot_base_sauce``, ``service_charge_min_spend``,
       ``market_price_by_weight``) with ``printed_price_text = None`` when unprinted.
     - Reuses ``lio_menu.INGREDIENTS`` (16 closed keys) and ``lio_menu._ABSENCE`` anti-guarantee
       filter (``allergen_guarantee: False``).
  5. **OTC Medicine Scene (STRICT ADR-0018 §2.4 Pharmacist Gate)**:
     - ZERO hardcoded bilingual drug/ingredient translation maps!
     - Safety negation parsing for ``严禁口服`` / ``禁止口服`` / ``不可口服`` / ``切勿吞服`` /
       ``do not swallow`` / ``not for oral use`` so external-use boxes are NEVER misclassified
       as oral (``口服``)!
     - Forces all output through ``bilingual_meds.assert_no_medical_redline`` (blocks dosage
       advice, diagnosis, prescription, cure claims, hospital commission / referral fee).
     - Fail-closed: unverified products return physical packaging marks ONLY + pure Simplified
       Chinese pharmacist ShowCard (``谢谢`` count == 1) + ``120`` emergency.
"""
from __future__ import annotations

from base64 import b64decode
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import math
import re
import threading
import time
import unicodedata
from typing import Any, Callable, Literal, Mapping, Sequence

from .commerce.orders.pii_guard import SensitiveDataError, assert_no_sensitive_data, normalize_key_snake
from .commerce.pharmacy.bilingual_meds import (
    BilingualMedicationRepository,
    DISCLAIMER_EN,
    DISCLAIMER_VERSION,
    DISCLAIMER_ZH,
    InMemoryBilingualMedicationRepository,
    MedicalRedlineError,
    MedicationRecord,
    VerifiedMedicationView,
    assert_no_medical_redline,
    gate_verified_medication,
)
from .lio_harness.visual import sanitize_screen_ocr
from .lio_menu import INGREDIENTS as MENU_INGREDIENTS, _ABSENCE as MENU_ABSENCE_RE
from .voice_lens_budget import UserTier, VoiceLensBudgetGuard, VoiceLensLatencyTracker
from .voice_lens_config import (
    FACE_AREA_BLOCK_THRESHOLD,
    LIVE_LENS_MAX_BODY_BYTES,
    OCR_FIRST_CONFIDENCE_THRESHOLD,
    PROVIDER_DASHSCOPE_SG,
    QWEN_FLASH_MODEL,
    QWEN_VL_OCR_MODEL,
    SUPPORTED_LENS_SCENES,
    assert_provider_allowed,
    require_live_lens_enhance_enabled,
)
from .voice_lens_i18n import (
    ALLERGEN_CROSS_CONTAMINATION_I18N,
    HIDDEN_CHARGE_COPY_I18N,
    OTC_MARK_LABELS_I18N,
    OTC_NON_CLINICAL_WARNING_I18N,
    OTC_PHARMACIST_SHOW_CARD_ZH,
    PRIVACY_BLOCK_MESSAGES_I18N,
    normalize_voice_lens_locale,
)
from .voice_lens_key_pool import KeyPoolExhaustedError, ProviderKeyPool

LensScene = Literal['menu', 'ingredient_label', 'otc_medicine', 'sign_metro', 'shop_qr']

# Forbidden user-profile keys (allergens/dietary needs must NEVER leave the iOS device!)
FORBIDDEN_USER_ALLERGEN_KEYS: frozenset[str] = frozenset((
    'user_allergens',
    'food_allergies',
    'drug_allergies',
    'allergies',
    'diet_restrictions',
    'dietary_needs',
    'medical_card',
))

# Privacy patterns (Chinese license plates 7-char standard + 8-char NEV, case-insensitive Latin letters,
# allowing adjacent Chinese prefixes such as `车牌京A12345`, plus spaced/hyphenated 18-digit CN ID w/ GB 11643)
_CN_PROVINCE_PREFIX = '京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领'
_CN_LICENSE_PLATE_RE = re.compile(
    rf'(?i)(?<![A-Za-z0-9])[{_CN_PROVINCE_PREFIX}][A-HJ-NP-Z][·•\-\s]?'
    r'(?:[DF][A-HJ-NP-Z0-9][0-9]{4}|[0-9]{5}[DF]|[A-HJ-NP-Z0-9]{4}[A-HJ-NP-Z0-9挂学警港澳])'
    r'(?![A-Za-z0-9])'
)
_SPACED_CN_ID_RE = re.compile(
    r'(?<![0-9])([1-8][0-9]{5}[\s.\-]?(?:19|20)[0-9]{2}[\s.\-]?(?:0[1-9]|1[0-2])[\s.\-]?'
    r'(?:0[1-9]|[12][0-9]|3[01])[\s.\-]?[0-9]{3}[0-9Xx])(?![0-9])'
)
_CN_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_CN_ID_CHECK = '10X98765432'
_ICAO_MRZ_RE = re.compile(r'(?i)(?:P<[A-Z]{3}[A-Z<]{10,}|[A-Z0-9<]{18,}<<[A-Z0-9<]{4,})')
_NMPA_CODE_RE = re.compile(r'(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})')
_EAN13_RE = re.compile(r'(?<![0-9])69[0-9]{11}(?![0-9])')
_PRICE_EXTRACT_RE = re.compile(
    r'(?:¥|￥)\s*\d{1,4}(?:\.\d{1,2})?(?:\s*/\s*(?:位|人|份|锅|斤|两|500g|50g|盒|包))?'
    r'|\d{1,4}(?:\.\d{1,2})?\s*(?:元|块)(?:\s*/\s*(?:位|人|份|锅|斤|两|500g|50g|盒|包))?'
    r'|\d{1,2}\s*%'
)

# Hidden charge deterministic rules (spec §3.3)
_HIDDEN_CHARGE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('tea_cover_fee', ('茶位费', '茶水费', '餐位费', '席位费', '茶芥')),
    ('tableware_tissue_fee', ('消毒餐具', '餐具费', '纸巾费', '湿巾费', '餐巾纸')),
    ('hotpot_base_sauce', ('锅底费', '鸳鸯锅', '调料费', '自助小料', '油碟费', '小料费', '蘸料费')),
    ('service_charge_min_spend', ('服务费', '最低消费', '包间费', '包房费', '加收10%', '加收15%')),
    ('market_price_by_weight', ('时价', '按斤', '按两', '/斤', '/两', '每斤', '每两', '/500g', '/50g')),
)

# Menu ingredient deterministic keyword hints (16 closed categories from lio_menu.INGREDIENTS)
_MENU_INGREDIENT_HINTS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ('peanut', ('花生', '花生油', '花生酱', '宫保'), 'likely'),
    ('tree_nut', ('核桃', '腰果', '杏仁', '松子', '榛子', '开心果'), 'likely'),
    ('shellfish', ('虾', '蟹', '贝', '蚝油', '牡蛎', '扇贝', '蛤蜊', '龙虾', '鱿鱼', '章鱼'), 'likely'),
    ('fish', ('鱼', '鱼露', '三文鱼', '鳕鱼', '鳗鱼'), 'likely'),
    ('egg', ('鸡蛋', '鸭蛋', '蛋黄', '蛋白', '蛋液', '蛋炒饭'), 'likely'),
    ('dairy', ('牛奶', '奶酪', '黄油', '奶油', '芝士', '炼乳', '酸奶', '乳清'), 'likely'),
    ('gluten', ('小麦', '面粉', '面条', '饺子', '包子', '馒头', '面包', '麦芽', '麸质', '酱油', '生抽', '老抽'), 'likely'),
    ('soy', ('大豆', '黄豆', '豆腐', '豆浆', '酱油', '生抽', '老抽', '豆瓣酱', '豆豉', '腐乳'), 'likely'),
    ('sesame', ('芝麻', '黑芝麻', '白芝麻', '麻酱', '香油', '麻油'), 'likely'),
    ('pork', ('猪肉', '五花肉', '排骨', '培根', '火腿', '猪油', '腊肉', '红烧肉'), 'likely'),
    ('beef', ('牛肉', '牛腩', '肥牛', '牛排', '牛油'), 'likely'),
    ('lamb', ('羊肉', '羊排', '羊蝎子'), 'likely'),
    ('poultry', ('鸡肉', '鸡丁', '鸭肉', '鹅肉', '鸡腿'), 'likely'),
    ('alcohol', ('料酒', '黄酒', '绍兴酒', '白酒', '啤酒', '红酒', '醪糟', '酒酿'), 'possible'),
    ('coriander', ('香菜', '芫荽'), 'possible'),
    ('animal_broth', ('高汤', '骨汤', '鸡精', '鸡粉', '猪骨', '牛骨'), 'possible'),
)

# OTC physical packaging mark patterns & safety negation rules (ADR-0018 §2.4)
# Bounded clause negation (<=16 non-clause-break chars, never crossing commas/sentences, never matching `非处方药`):
# catches `严禁口服`, `外用 严禁儿童口服`, `严禁入眼及口服`, `切勿误服、口服`, `不可给儿童吞服`, etc.
_OTC_NEGATED_ORAL_RE = re.compile(
    r'(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|切莫|严忌|不宜|勿|忌|禁|非供|非用于)'
    r'[^\n。；;!！，,]{0,16}?'
    r'(?:口服|内服|吞服)'
)
_OTC_EN_NEGATED_ORAL_RE = re.compile(
    r'(?i)(?:\b(?:do\s+not|don\'t|never|not\s+for)\s+(?:[^\n.;!,]{0,30}?\b)?(?:swallow|ingest|oral|orally|internal\s+use)\b|'
    r'\bexternal\s+use\s+only\b)'
)
_OTC_NEGATED_EXTERNAL_RE = re.compile(
    r'(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|切莫|严忌|不宜|勿|忌|禁|非供|非用于)'
    r'[^\n。；;!！，,]{0,16}?'
    r'外用'
)
_OTC_MFG_RE = re.compile(r'生产日期\s*[:：]?\s*[0-9]{4}(?:[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?)?')
_OTC_EXP_RE = re.compile(r'有效期(?:至)?\s*[:：]?\s*(?:[0-9]{4}[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?|[0-9]{1,3}\s*(?:个月|月|年|天))')
_OTC_LOT_RE = re.compile(r'(?:产品|生产)?批号\s*[:：]?\s*[A-Za-z0-9._-]{2,24}')
_OTC_DISPLAY_DOSAGE_RE = re.compile(
    r'(?i)(?:一次\s*(?:\d+|[一二三四五六七八九十两半]+)\s*(?:片|粒|袋|包|颗|丸|滴|支|瓶|毫升|毫克|克|ml|mg|g)|'
    r'一日\s*(?:\d+|[一二三四五六七八九十]+)\s*次)'
)
_OTC_PRESCRIPTION_REQUEST_RE = re.compile(
    r'(?i)(?:\bprescribe\b|\bprescription\s+advice\b|\bwhat\s+dose\b|\bhow\s+many\s+(?:pills|tablets|capsules)\b|'
    r'开处方|处方建议|帮我开药|吃几片|吃几粒|一次吃多少)'
)
_SHOP_FORBIDDEN_CLAIM_RE = re.compile(
    r'(?i)(?:\b(?:100%\s*authentic|guaranteed\s+authentic|fake\s+shop|scam\s+store|cheapest\s+in\s+china|commission|kickback|referral\s+fee)\b|'
    r'绝对正品|保证真货|黑店|骗子店|全网最低|导购返佣|购物返佣|回扣|提成)'
)


class LiveLensPrivacyViolationError(ValueError):
    """Raised fail-closed when client privacy attestation fails or PII/plate/EXIF is detected."""


class LiveLensPayloadError(ValueError):
    """Raised on malformed, oversized, or unsupported Live Lens enhance inputs."""


def _normalize_security_text(text: str) -> str:
    cleaned = ''.join(ch for ch in text if ch in '\n\r\t' or unicodedata.category(ch) not in ('Cc', 'Cf'))
    return unicodedata.normalize('NFKC', cleaned)


def _is_valid_cn_id(raw: str) -> bool:
    digits = ''.join(ch for ch in raw.upper() if ch.isdigit() or ch == 'X')
    if len(digits) != 18 or not digits[:17].isdigit():
        return False
    total = sum(int(d) * w for d, w in zip(digits[:17], _CN_ID_WEIGHTS))
    return _CN_ID_CHECK[total % 11] == digits[17]


def detect_sensitive_privacy_reason(text: str) -> str | None:
    """Detect license plates, ICAO passport MRZ, spaced/contiguous CN IDs, passports, PANs, or CVV."""
    norm = _normalize_security_text(text)
    if _CN_LICENSE_PLATE_RE.search(norm):
        return 'license_plate_detected'
    if _ICAO_MRZ_RE.search(norm):
        return 'passport_mrz_detected'
    scrubbed = _NMPA_CODE_RE.sub(' ', norm)
    scrubbed = _EAN13_RE.sub(' ', scrubbed)
    for match in _SPACED_CN_ID_RE.finditer(scrubbed):
        if _is_valid_cn_id(match.group(1)):
            return 'sensitive_document_detected'
    try:
        assert_no_sensitive_data(scrubbed, context='live_lens.ocr')
    except SensitiveDataError:
        return 'sensitive_document_detected'
    return None


def jpeg_has_forbidden_exif_or_gps(raw_bytes: bytes) -> bool:
    """Fail-closed JPEG marker verifier: rejects APP1..APP15, COM (0xFE), or missing SOS/EOI.

    Properly skips repeated 0xFF fill bytes and standalone TEM (0x01) / RSTn (0xD0..0xD7) markers.
    """
    n = len(raw_bytes)
    if n < 4 or raw_bytes[0] != 0xFF or raw_bytes[1] != 0xD8:
        return True
    pos = 2
    saw_sos = False
    while pos < n:
        if raw_bytes[pos] != 0xFF:
            return True
        while pos < n and raw_bytes[pos] == 0xFF:
            pos += 1
        if pos >= n:
            return True
        marker = raw_bytes[pos]
        pos += 1
        if marker == 0xD9:  # EOI before SOS -> malformed empty image
            return not saw_sos
        if marker == 0xDA:  # SOS: require valid scan header + trailing EOI (0xFF 0xD9)
            if pos + 2 > n:
                return True
            sos_len = (raw_bytes[pos] << 8) | raw_bytes[pos + 1]
            if sos_len < 2 or pos + sos_len > n:
                return True
            saw_sos = True
            # Verify entropy-coded scan terminates with EOI (0xFF 0xD9)
            scan_pos = pos + sos_len
            while scan_pos < n - 1:
                if raw_bytes[scan_pos] == 0xFF:
                    nxt = raw_bytes[scan_pos + 1]
                    if nxt == 0x00 or (0xD0 <= nxt <= 0xD7):
                        scan_pos += 2
                        continue
                    if nxt == 0xD9:
                        return False  # Clean JPEG with SOS + EOI and zero forbidden metadata!
                    if nxt == 0xFF:
                        scan_pos += 1
                        continue
                    return True  # Unexpected marker inside/after scan
                scan_pos += 1
            return True  # Truncated: missing EOI!
        if marker == 0x00 or marker == 0x01 or (0xD0 <= marker <= 0xD7):
            continue
        if pos + 2 > n:
            return True
        seg_len = (raw_bytes[pos] << 8) | raw_bytes[pos + 1]
        if seg_len < 2 or pos + seg_len > n:
            return True
        # Reject ALL APP1..APP15 (Exif, GPS, XMP, ICC/MPO, IPTC, MakerNote) and COM (0xFE)
        if (0xE1 <= marker <= 0xEF) or marker == 0xFE:
            return True
        pos += seg_len
    return True


def _assert_no_forbidden_allergen_keys(obj: Any) -> None:
    """Recursively reject user allergen/medical profile keys at any nesting depth (privacy split)."""
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            norm = normalize_key_snake(str(k))
            if norm in FORBIDDEN_USER_ALLERGEN_KEYS:
                raise LiveLensPrivacyViolationError('user_allergens_must_never_be_uploaded')
            _assert_no_forbidden_allergen_keys(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _assert_no_forbidden_allergen_keys(item)


def validate_client_privacy_gate(gate: Mapping[str, Any] | None) -> None:
    """Enforce mandatory client privacy gate attestation (Spec §4.4 Contract C)."""
    if not isinstance(gate, Mapping):
        raise LiveLensPrivacyViolationError('missing_client_privacy_gate')
    required_true = (
        'roi_crop_applied',
        'exif_gps_stripped',
        'face_detection_ran',
        'passport_mrz_cnid_pan_blocked',
        'user_allergens_never_uploaded',
    )
    for key in required_true:
        if gate.get(key) is not True:
            raise LiveLensPrivacyViolationError(f'privacy_gate_failed:{key}')
    threshold = gate.get('face_area_block_threshold', FACE_AREA_BLOCK_THRESHOLD)
    if type(threshold) not in (int, float) or float(threshold) > FACE_AREA_BLOCK_THRESHOLD:
        raise LiveLensPrivacyViolationError('privacy_gate_failed:face_area_block_threshold')


def extract_hidden_charges(ocr_lines: Sequence[str], *, locale: str) -> list[dict[str, object]]:
    """Extract China restaurant hidden charges with objective neutral 8-lang notes and null-safe prices."""
    loc = normalize_voice_lens_locale(locale)
    found: list[dict[str, object]] = []
    seen_kinds: set[str] = set()
    for raw_line in ocr_lines:
        norm = _normalize_security_text(raw_line).strip()
        if not norm:
            continue
        for kind, keywords in _HIDDEN_CHARGE_RULES:
            if kind in seen_kinds:
                continue
            if any(kw in norm for kw in keywords):
                seen_kinds.add(kind)
                price_match = _PRICE_EXTRACT_RE.search(norm)
                printed_price = price_match.group(0).strip() if price_match else None
                copy_entry = HIDDEN_CHARGE_COPY_I18N[kind]
                title_map = copy_entry['title']
                note_map = copy_entry['note']
                assert isinstance(title_map, Mapping) and isinstance(note_map, Mapping)
                found.append({
                    'charge_kind': kind,
                    'severity': copy_entry['severity'],
                    'source_line': norm[:80],
                    'printed_price_text': printed_price,
                    'title': title_map[loc],
                    'note': note_map[loc],
                    'show_card_zh': copy_entry['show_card_zh'],
                    'show_card_thank_you_count': str(copy_entry['show_card_zh']).count('谢谢'),
                })
    return found


def _extract_menu_items_deterministic(ocr_lines: Sequence[str]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for idx, raw_line in enumerate(ocr_lines):
        norm = _normalize_security_text(raw_line).strip()
        if not norm:
            continue
        contains: dict[str, str] = {}
        for ing_key, keywords, certainty in _MENU_INGREDIENT_HINTS:
            if ing_key in MENU_INGREDIENTS and any(kw in norm for kw in keywords):
                contains[ing_key] = certainty
        price_m = _PRICE_EXTRACT_RE.search(norm)
        printed_price = price_m.group(0).strip() if price_m else None
        items.append({
            'line_index': idx,
            'source_text': norm[:80],
            'printed_price_text': printed_price,
            'contains': contains,
        })
    return items


def assert_no_absence_guarantee(payload: Any) -> None:
    """Enforce lio_menu._ABSENCE redline: never emit 'safe / peanut-free / 100% halal / 不含 / 安全'."""
    if isinstance(payload, str):
        if MENU_ABSENCE_RE.search(payload):
            raise ValueError('forbidden_allergen_absence_guarantee')
        return
    if isinstance(payload, Mapping):
        for k, v in payload.items():
            if k in ('cross_contamination_disclaimer', 'disclaimer', 'note', 'source_text', 'source_line'):
                continue
            assert_no_absence_guarantee(v)
        return
    if isinstance(payload, (list, tuple)):
        for item in payload:
            assert_no_absence_guarantee(item)


def evaluate_otc_medicine_card(
    ocr_lines: Sequence[str],
    *,
    locale: str,
    medication_repo: BilingualMedicationRepository | None = None,
    verified_record: MedicationRecord | VerifiedMedicationView | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """ADR-0018 §2.4 fail-closed OTC packaging card pipeline (ZERO hardcoded drug translations!).

    Order of operations (P0-4 safety invariant):
      1. Run `assert_no_medical_redline` + prescription-request check FIRST on the FULL normalized
         text (never pre-strip clauses that could hide dosage advice / diagnosis / kickbacks!).
      2. Parse safety negation phrases (`严禁口服`, `外用 严禁儿童口服`, `严禁入眼及口服`, `切勿误服、口服`,
         `Do NOT swallow`) FIRST on the FULL normalized text so negation warnings are never erased.
      3. Strip isolated printed dosage tokens only from non-clinical physical-mark extraction.
    """
    loc = normalize_voice_lens_locale(locale)
    joined = '\n'.join(_normalize_security_text(line) for line in ocr_lines if isinstance(line, str))

    # Step 1: Redline guard on FULL normalized OCR text (exempting ONLY NMPA codes & retail EAN-13)
    stripped_exempt = _EAN13_RE.sub(' ', _NMPA_CODE_RE.sub(' ', joined))
    if _OTC_PRESCRIPTION_REQUEST_RE.search(stripped_exempt):
        raise MedicalRedlineError('otc_prescription_or_dosage_prohibited')
    assert_no_medical_redline(stripped_exempt, context='voice_lens.otc_in')

    # Step 2: Safety negation parsing on FULL normalized text BEFORE any dosage display stripping!
    has_do_not_swallow = bool(
        _OTC_NEGATED_ORAL_RE.search(joined) or _OTC_EN_NEGATED_ORAL_RE.search(joined)
    )
    has_negated_external = bool(_OTC_NEGATED_EXTERNAL_RE.search(joined))
    oral_scrubbed = _OTC_EN_NEGATED_ORAL_RE.sub(' ', _OTC_NEGATED_ORAL_RE.sub(' ', joined))
    external_scrubbed = _OTC_NEGATED_EXTERNAL_RE.sub(' ', joined)

    has_positive_oral = (not has_do_not_swallow) and ('口服' in oral_scrubbed)
    has_positive_external = (not has_negated_external) and (
        '外用' in external_scrubbed or bool(re.search(r'(?i)\bexternal\s+use\b', external_scrubbed))
    )

    # Step 3: Strip isolated printed dosage numbers before extracting physical packaging metadata
    non_dosage_text = _OTC_DISPLAY_DOSAGE_RE.sub(' ', joined)

    # Extract physical packaging badges & codes ONLY
    otc_badges: list[str] = []
    if '甲类非处方药' in non_dosage_text or '红标OTC' in non_dosage_text:
        otc_badges.append('otc_red')
    if '乙类非处方药' in non_dosage_text or '绿标OTC' in non_dosage_text:
        otc_badges.append('otc_green')
    if '处方药' in non_dosage_text and '非处方药' not in non_dosage_text:
        otc_badges.append('rx_reference_only')
    if re.search(r'(?i)\bRx\b', non_dosage_text) and 'rx_reference_only' not in otc_badges:
        otc_badges.append('rx_reference_only')

    nmpa_codes = list(dict.fromkeys(re.sub(r'\s+', '', m.group(0)) for m in _NMPA_CODE_RE.finditer(non_dosage_text)))
    batch_expiry = list(dict.fromkeys([
        *[m.group(0) for m in _OTC_MFG_RE.finditer(non_dosage_text)],
        *[m.group(0) for m in _OTC_LOT_RE.finditer(non_dosage_text)],
        *[m.group(0) for m in _OTC_EXP_RE.finditer(non_dosage_text)],
    ]))

    route_marks: list[str] = []
    if has_do_not_swallow:
        route_marks.append('do_not_swallow')
        if 'external_only' not in otc_badges:
            otc_badges.append('external_only')
    if has_positive_external and 'external_only' not in otc_badges:
        otc_badges.append('external_only')
    if has_positive_external:
        route_marks.append('external_only')
    if has_positive_oral:
        route_marks.append('oral_mark')

    # Pharmacist-verified lookup ONLY via bilingual_meds.py (never hardcoded drug dicts!)
    verified_dict: dict[str, object] | None = None
    if isinstance(verified_record, VerifiedMedicationView):
        verified_dict = verified_record.to_dict()
    elif isinstance(verified_record, MedicationRecord):
        gated = gate_verified_medication(verified_record, now=now)
        if gated is not None:
            verified_dict = gated.to_dict()
    elif medication_repo is not None:
        for line in ocr_lines:
            candidate = _normalize_security_text(line).strip()
            if not candidate:
                continue
            found = medication_repo.lookup_verified_medication(candidate, now=now)
            if found is not None:
                verified_dict = found.to_dict()
                break

    physical_marks_localized = [
        {'mark_key': key, 'label': OTC_MARK_LABELS_I18N[key][loc]}
        for key in list(dict.fromkeys([*otc_badges, *route_marks]))
        if key in OTC_MARK_LABELS_I18N
    ]

    result: dict[str, object] = {
        'scene': 'otc_medicine',
        'pharmacist_verification_required': verified_dict is None,
        'pharmacist_review_status': 'verified' if verified_dict is not None else 'unverified_physical_marks_only',
        'verified_medication': verified_dict,
        'physical_marks': physical_marks_localized,
        'route_marks': route_marks,
        'do_not_swallow_warning': has_do_not_swallow,
        'classified_as_oral': has_positive_oral,
        'nmpa_approval_codes': nmpa_codes,
        'batch_expiry_marks': batch_expiry,
        'pharmacist_show_card_zh': OTC_PHARMACIST_SHOW_CARD_ZH,
        'pharmacist_show_card_thank_you_count': OTC_PHARMACIST_SHOW_CARD_ZH.count('谢谢'),
        'emergency_number_cn': '120',
        'disclaimer_version': DISCLAIMER_VERSION,
        'disclaimer_en': DISCLAIMER_EN,
        'disclaimer_zh': DISCLAIMER_ZH,
        'non_clinical_warning': OTC_NON_CLINICAL_WARNING_I18N[loc],
        'non_clinical_only': True,
        'physical_marks_only': verified_dict is None,
    }

    # Defense-in-depth output check through bilingual_meds.assert_no_medical_redline
    check_copy = {
        k: v for k, v in result.items()
        if k not in ('disclaimer_en', 'disclaimer_zh', 'non_clinical_warning', 'verified_medication')
    }
    assert_no_medical_redline(check_copy, context='voice_lens.otc_out')
    return result


def compute_china_tax_refund_estimate(amount_cny: float) -> dict[str, object]:
    """Neutral China departure tax refund reference calculator (11% VAT refund, >= ¥200 threshold)."""
    if not isinstance(amount_cny, (int, float)) or amount_cny <= 0:
        return {'eligible': False, 'threshold_cny': 200, 'estimated_refund_cny': 0.0, 'net_rate_percent': 9.0}
    eligible = amount_cny >= 200.0
    gross_11 = round(amount_cny * 0.11, 2) if eligible else 0.0
    net_9 = round(amount_cny * 0.09, 2) if eligible else 0.0  # after ~2% agency handling fee
    return {
        'eligible': eligible,
        'threshold_cny': 200,
        'gross_vat_refund_11pct_cny': gross_11,
        'estimated_net_refund_9pct_cny': net_9,
        'refund_rate_percent': 11.0,
    }


@dataclass
class LiveLensEnhanceEngine:
    """Live Lens 30fps backend enhancement orchestrator with LRU cache, privacy & cost guards."""

    budget_guard: VoiceLensBudgetGuard = field(default_factory=VoiceLensBudgetGuard)
    latency_tracker: VoiceLensLatencyTracker = field(default_factory=VoiceLensLatencyTracker)
    visual_key_pool: ProviderKeyPool | None = None
    medication_repo: BilingualMedicationRepository = field(default_factory=InMemoryBilingualMedicationRepository)
    vlm_ocr_runner: Callable[[bytes, str], list[str]] | None = None
    max_cache_entries: int = 256
    env: Mapping[str, str] | None = None
    _cache_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _ocr_cache: OrderedDict[str, dict[str, object]] = field(default_factory=OrderedDict, init=False, repr=False)

    def _cache_get(self, key: str) -> dict[str, object] | None:
        with self._cache_lock:
            hit = self._ocr_cache.get(key)
            if hit is not None:
                self._ocr_cache.move_to_end(key)
            return hit

    def _cache_put(self, key: str, value: dict[str, object]) -> None:
        with self._cache_lock:
            self._ocr_cache[key] = value
            self._ocr_cache.move_to_end(key)
            while len(self._ocr_cache) > self.max_cache_entries:
                self._ocr_cache.popitem(last=False)

    def enhance(
        self,
        payload: Mapping[str, Any],
        *,
        scope: str,
        tier: UserTier = 'free',
        env_override: Mapping[str, str] | None = None,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Run Live Lens enhancement for one privacy-gated ROI frame or OCR-first payload."""
        t0 = time.perf_counter()
        env_src = env_override if env_override is not None else self.env
        require_live_lens_enhance_enabled(env_src)

        if not isinstance(payload, Mapping):
            raise LiveLensPayloadError('payload must be a mapping')

        # Strict privacy split: recursively reject user allergens/medical profile at any nesting depth
        _assert_no_forbidden_allergen_keys(payload)

        scene = str(payload.get('scene') or '').strip()
        if scene not in SUPPORTED_LENS_SCENES:
            raise LiveLensPayloadError('unsupported_lens_scene')

        locale = normalize_voice_lens_locale(str(payload.get('locale') or 'en'))
        validate_client_privacy_gate(payload.get('client_privacy_gate'))

        raw_lines = payload.get('ocr_lines') or []
        if not isinstance(raw_lines, list) or any(not isinstance(item, str) for item in raw_lines):
            raise LiveLensPayloadError('ocr_lines must be a list of strings')

        raw_conf = payload.get('ocr_confidence', 1.0)
        if type(raw_conf) is bool or not isinstance(raw_conf, (int, float)) or not math.isfinite(float(raw_conf)):
            raise LiveLensPayloadError('invalid_ocr_confidence')
        ocr_confidence = float(raw_conf)
        if not (0.0 <= ocr_confidence <= 1.0):
            raise LiveLensPayloadError('ocr_confidence must be in [0.0, 1.0]')

        if 'quoted_amount_cny' in payload and payload['quoted_amount_cny'] is not None:
            raw_amt = payload['quoted_amount_cny']
            if type(raw_amt) is bool or not isinstance(raw_amt, (int, float)) or not math.isfinite(float(raw_amt)) or float(raw_amt) < 0:
                raise LiveLensPayloadError('invalid_quoted_amount_cny')

        roi_b64 = payload.get('roi_image_b64')
        uses_image_vlm = bool(roi_b64) and ocr_confidence < OCR_FIRST_CONFIDENCE_THRESHOLD

        # Validate & sanitize image bytes (strict <= 1MB, ZERO EXIF/GPS/APP2..15/COM, valid SOS+EOI!)
        roi_bytes: bytes | None = None
        if roi_b64 is not None:
            if not isinstance(roi_b64, str) or not roi_b64.strip():
                raise LiveLensPayloadError('invalid roi_image_b64')
            try:
                roi_bytes = b64decode(roi_b64, validate=True)
            except ValueError as exc:
                raise LiveLensPayloadError('invalid base64 roi_image_b64') from exc
            if not (0 < len(roi_bytes) <= LIVE_LENS_MAX_BODY_BYTES):
                raise LiveLensPayloadError('roi_image_exceeds_1mb_limit')
            if jpeg_has_forbidden_exif_or_gps(roi_bytes):
                raise LiveLensPrivacyViolationError('exif_or_gps_metadata_detected')

        # Server-side defense-in-depth PII / license-plate / MRZ / prompt-injection scrub on OCR lines
        sanitized_lines: list[str] = []
        stripped_injections = 0
        for line in raw_lines:
            privacy_hit = detect_sensitive_privacy_reason(line)
            if privacy_hit is not None:
                return {
                    'ok': False,
                    'status_code': 422,
                    'code': privacy_hit,
                    'blocked_by_privacy_gate': True,
                    'message': PRIVACY_BLOCK_MESSAGES_I18N['sensitive_document_or_plate'][locale],
                    'training_ineligible': True,
                }
            cleaned = sanitize_screen_ocr(line)
            stripped_injections += cleaned.stripped_injection_lines
            if cleaned.text.strip():
                sanitized_lines.append(cleaned.text.strip())

        cache_sig = hashlib.sha256(
            f'{scene}|{locale}|{"|".join(sanitized_lines)}'.encode('utf-8')
        ).hexdigest()[:24]
        cached = self._cache_get(cache_sig) if not uses_image_vlm and scene in ('menu', 'ingredient_label') else None
        cache_hit = cached is not None

        # P0-2: Atomic budget & quota gate MUST execute BEFORE any paid VLM call or key lease!
        gate = self.budget_guard.check_and_consume_lens_call(
            scope=scope,
            tier=tier,
            uses_image_vlm=uses_image_vlm,
            cache_hit=cache_hit,
        )
        if not gate.allowed:
            return {
                'ok': False,
                'status_code': gate.status_code,
                'code': gate.code,
                'fallback': 'track3_on_device',
                'retry_after_seconds': gate.retry_after_seconds,
                'training_ineligible': True,
            }

        # Optional ROI visual OCR fallback ONLY after budget/quota pre-reservation succeeded
        if uses_image_vlm and roi_bytes is not None:
            assert_provider_allowed(PROVIDER_DASHSCOPE_SG, model=QWEN_VL_OCR_MODEL)
            assert_provider_allowed(PROVIDER_DASHSCOPE_SG, model=QWEN_FLASH_MODEL)
            if self.vlm_ocr_runner is not None:
                lease = None
                if self.visual_key_pool is not None:
                    try:
                        lease = self.visual_key_pool.acquire()
                    except KeyPoolExhaustedError:
                        return {
                            'ok': False,
                            'status_code': 503,
                            'code': 'cloud_capacity',
                            'fallback': 'track3_on_device',
                            'training_ineligible': True,
                        }
                try:
                    extracted = self.vlm_ocr_runner(roi_bytes, scene)
                    if lease is not None and self.visual_key_pool is not None:
                        self.visual_key_pool.report_success(lease.alias)
                except Exception:
                    if lease is not None and self.visual_key_pool is not None:
                        self.visual_key_pool.report_failure(lease.alias, http_status=502)
                    raise
                finally:
                    if lease is not None and self.visual_key_pool is not None:
                        self.visual_key_pool.release(lease.alias)
                for line in extracted:
                    privacy_hit = detect_sensitive_privacy_reason(line)
                    if privacy_hit is not None:
                        return {
                            'ok': False,
                            'status_code': 422,
                            'code': privacy_hit,
                            'blocked_by_privacy_gate': True,
                            'message': PRIVACY_BLOCK_MESSAGES_I18N['sensitive_document_or_plate'][locale],
                            'training_ineligible': True,
                        }
                    cleaned = sanitize_screen_ocr(line)
                    if cleaned.text.strip():
                        sanitized_lines.append(cleaned.text.strip())

        path_mode = 'roi_vlm' if uses_image_vlm else 'ocr_fast'
        if cached is not None:
            card = dict(cached)
        elif scene in ('menu', 'ingredient_label'):
            items = _extract_menu_items_deterministic(sanitized_lines)
            hidden_charges = extract_hidden_charges(sanitized_lines, locale=locale)
            card = {
                'scene': scene,
                'items': items,
                'hidden_charges': hidden_charges,
                'allergen_guarantee': False,
                'user_allergens_matched_on_device_only': True,
                'cross_contamination_disclaimer': ALLERGEN_CROSS_CONTAMINATION_I18N[locale],
            }
            assert_no_absence_guarantee(card)
            self._cache_put(cache_sig, card)
        elif scene == 'otc_medicine':
            card = evaluate_otc_medicine_card(
                sanitized_lines,
                locale=locale,
                medication_repo=self.medication_repo,
                now=now,
            )
        elif scene == 'shop_qr':
            joined_shop = ' '.join(sanitized_lines)
            if _SHOP_FORBIDDEN_CLAIM_RE.search(joined_shop):
                raise LiveLensPayloadError('forbidden_shop_claim_or_commission')
            amount_cny = payload.get('quoted_amount_cny')
            tax_refund = (
                compute_china_tax_refund_estimate(float(amount_cny))
                if isinstance(amount_cny, (int, float))
                else None
            )
            card = {
                'scene': 'shop_qr',
                'neutral_checkpoints_only': True,
                'zero_commission_policy': True,
                'tax_refund_estimate': tax_refund,
                'ocr_lines': sanitized_lines,
            }
        else:  # sign_metro
            card = {
                'scene': 'sign_metro',
                'on_device_preferred': True,
                'zero_odbl_osm_coordinates': True,
                'ocr_lines': sanitized_lines,
            }

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.latency_tracker.record('lens_vlm_ms' if uses_image_vlm else 'lens_ocr_fast_ms', elapsed_ms)

        return {
            'ok': True,
            'status_code': 200,
            'schema': 'g2c.live_lens_enhance.v1',
            'path_mode': path_mode,
            'cache_hit': cache_hit,
            'stripped_injection_lines': stripped_injections,
            'remaining_daily_calls': gate.remaining_daily_calls,
            'latency_ms': round(elapsed_ms, 2),
            'training_ineligible': True,
            'card': card,
        }
