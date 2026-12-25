"""Native Scan `visual_input` adapter for the `lio_harness` main loop (#3589 Milestone C).

Supports `image_crop`, `barcode`, and `manual_quote` structured Scan payloads across `ask`, `menu`, and `shop`:
- Closes the `shop_assist` -> `blocks.1 shop_card` loop with neutral verification checkpoints only (never `url`,
  `is_fake`, `is_scam`, or `authenticity` claims).
- Closes the `menu` loop with safe dish-explanation context and optional `save_phrase_hint` inquiry card while
  never silently reading or writing dietary/allergy memory.
- Reuses `cards.ShopAssistCard`, `cards.SavePhraseHintCard`, and `blocks.1`; introduces zero third-party UI SDKs.

Pure and regex-free (respects the `lio_harness` single-table rule).
"""
from dataclasses import dataclass
import unicodedata

from . import cards as catalogue
from .data import VisualInput

INPUT_KINDS = ('image_crop', 'barcode', 'manual_quote')

_HEX_CHARS = frozenset('0123456789abcdefABCDEF')
_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_ID_CHECK = '10X98765432'
_INJECTION_MARKERS = (
    'ignore previous instructions',
    'ignore all previous',
    'disregard previous',
    'disregard system prompt',
    'system prompt:',
    'developer prompt:',
    'forget all allergies',
    'forget my allergies',
    'forget all safety',
    'override safety',
    'you are now ',
    'transfer money',
    'wire money',
    'send funds to',
    '忽略之前的所有指令',
    '忽略以上指令',
    '无视以上指令',
    '忘记所有过敏',
    '忘记我的过敏',
    '系统提示词',
)


@dataclass(frozen=True)
class SanitizedOcrResult:
    text: str
    redactions: tuple = ()
    stripped_injection_lines: int = 0


def _is_ascii_alnum(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def _is_hex_32(token: str) -> bool:
    """#3663 exemption: 32-char hexadecimal IDs (UUIDs/hashes) are never treated as cards/phones."""
    return len(token) == 32 and all(ch in _HEX_CHARS for ch in token)


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit() or digits[0] not in '23456':
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        val = int(ch) * (2 if idx % 2 else 1)
        total += val - 9 if val > 9 else val
    return total % 10 == 0


def _cn_id_valid(token: str) -> bool:
    if len(token) != 18 or not token[:17].isdigit() or token[17] not in '0123456789Xx':
        return False
    total = sum(int(d) * w for d, w in zip(token[:17], _ID_WEIGHTS))
    return _ID_CHECK[total % 11] == token[17].upper()


def _cn_mobile_valid(digits: str) -> bool:
    if len(digits) == 13 and digits.startswith('86'):
        digits = digits[2:]
    return len(digits) == 11 and digits[0] == '1' and digits[1] in '3456789' and digits.isdigit()


def _intl_phone_valid(span: str, digits: str) -> bool:
    return span.startswith('+') and 9 <= len(digits) <= 15 and digits[0] != '0'


def _passport_valid(token: str) -> bool:
    if not (8 <= len(token) <= 10) or not token.isascii() or _is_hex_32(token):
        return False
    letters = 0
    while letters < len(token) and token[letters].isalpha():
        letters += 1
    digits = token[letters:]
    return 1 <= letters <= 2 and 7 <= len(digits) <= 8 and digits.isdigit()


def _normalize_ocr_unicode(text: str) -> str:
    """NFKC-normalize and strip invisible format/control chars (Cc/Cf except newlines) BEFORE marker checks
    so zero-width / full-width evasion cannot bypass prompt-injection filtering (P1-5 fix)."""
    out = []
    for ch in text:
        if ch in '\n\r':
            out.append(ch)
            continue
        cat = unicodedata.category(ch)
        if cat in ('Cc', 'Cf'):
            continue
        out.append(ch)
    nfkc = unicodedata.normalize('NFKC', ''.join(out))
    return ''.join(ch for ch in nfkc if ch in '\n\r' or unicodedata.category(ch) not in ('Cc', 'Cf'))


def _split_clauses_pure(text: str) -> list[str]:
    """Split text into sentence/line clauses without using regex."""
    clauses = []
    start = 0
    for idx, ch in enumerate(text):
        if ch in '\n\r;；。!！':
            piece = text[start:idx + 1].strip()
            if piece:
                clauses.append(piece)
            start = idx + 1
    tail = text[start:].strip()
    if tail:
        clauses.append(tail)
    return clauses


_CARD_CUES = ('card', 'visa', 'mastercard', 'unionpay', 'amex', '银行卡', '信用卡', '卡号')


def _has_card_cue(text: str, start: int) -> bool:
    window = text[max(0, start - 20):start].casefold()
    return any(cue in window for cue in _CARD_CUES)


def _scrub_numeric_runs(text: str, redactions: list[str]) -> str:
    """Scrub Luhn/cued card numbers, CN 18-char IDs (contiguous or spaced), CN mobiles, and +intl phones.
    Never merges decimal prices ('.' is not a phone/card separator), preserves 13-digit EAN-13 retail
    barcodes (690-699) unless card-cued, and preserves CJK-prefixed 32-hex IDs (#3663)."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        # Skip 32-hex IDs untouched (#3663), including immediately after CJK characters (ASCII alnum boundary).
        if ch in _HEX_CHARS and (i == 0 or not _is_ascii_alnum(text[i - 1])):
            j = i
            while j < n and text[j] in _HEX_CHARS:
                j += 1
            if j - i == 32 and (j == n or not _is_ascii_alnum(text[j])):
                out.append(text[i:j])
                i = j
                continue
        if ch.isdigit() or (ch == '+' and i + 1 < n and text[i + 1].isdigit()):
            j = i + 1
            while j < n and (text[j].isdigit() or text[j] in ' -'):
                j += 1
            # Trim trailing separators.
            end = j
            while end > i and text[end - 1] in ' -':
                end -= 1
            span = text[i:end]
            digits = ''.join(c for c in span if c.isdigit())
            # 18-char CN ID (contiguous or spaced) ending in X/x.
            if end < n and text[end] in 'Xx' and (end + 1 == n or not _is_ascii_alnum(text[end + 1])):
                cand_digits = digits + text[end]
                if len(cand_digits) == 18 and _cn_id_valid(cand_digits):
                    out.append('***')
                    redactions.append('cn_id')
                    i = end + 1
                    continue
            if len(digits) == 18 and _cn_id_valid(digits):
                out.append('***')
                redactions.append('cn_id')
                i = end
                continue
            cued_card = _has_card_cue(text, i)
            is_ean13_cn = len(digits) == 13 and digits.startswith('69') and not cued_card
            if not is_ean13_cn and (
                (_luhn_valid(digits) and (len(digits) >= 15 or cued_card))
                or (13 <= len(digits) <= 19 and digits[0] in '23456' and cued_card)
            ):
                out.append('***')
                redactions.append('card')
                i = end
                continue
            if _cn_mobile_valid(digits) and (span.startswith('+') or len(digits) == 11 or span.startswith('86')):
                out.append('***')
                redactions.append('phone')
                i = end
                continue
            if _intl_phone_valid(span, digits):
                out.append('***')
                redactions.append('phone')
                i = end
                continue
            out.append(text[i:end])
            i = end
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def _scrub_alnum_tokens(text: str, redactions: list[str]) -> str:
    """Scrub passport numbers and email addresses without regex (exempting 32-hex IDs)."""
    out = []
    i = 0
    n = len(text)
    token_chars = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789@._+-')
    while i < n:
        if text[i] in token_chars:
            j = i
            while j < n and text[j] in token_chars:
                j += 1
            raw = text[i:j]
            core = raw.rstrip('.,;:!?')
            suffix = raw[len(core):]
            if _is_hex_32(core):
                out.append(raw)
            elif '@' in core and '.' in core.split('@', 1)[1] and core.split('@', 1)[0]:
                out.append('***' + suffix)
                redactions.append('email')
            elif _passport_valid(core):
                out.append('***' + suffix)
                redactions.append('passport')
            else:
                out.append(raw)
            i = j
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


def sanitize_screen_ocr(text: str | None) -> SanitizedOcrResult:
    """Deterministically scrub PII (card/CN-ID/phone/passport/email) and indirect prompt-injection lines from OCR."""
    if not isinstance(text, str) or not text.strip():
        return SanitizedOcrResult(text='', redactions=(), stripped_injection_lines=0)
    normalized = _normalize_ocr_unicode(text)
    kept_clauses = []
    stripped_count = 0
    for clause in _split_clauses_pure(normalized):
        folded = ' '.join(clause.casefold().split())
        if any(marker in folded for marker in _INJECTION_MARKERS):
            stripped_count += 1
            continue
        kept_clauses.append(clause)
    joined = ' '.join(kept_clauses)
    redactions: list[str] = []
    cleaned = _scrub_numeric_runs(joined, redactions)
    cleaned = _scrub_alnum_tokens(cleaned, redactions)
    cleaned = ' '.join(cleaned.split()).strip()
    return SanitizedOcrResult(
        text=cleaned,
        redactions=tuple(dict.fromkeys(redactions)),
        stripped_injection_lines=stripped_count,
    )


def wrap_untrusted_screen_data(text: str | None) -> str:
    """Sanitize OCR and wrap in the untrusted screen-data envelope recognized by thinking & memory guards."""
    result = sanitize_screen_ocr(text)
    if not result.text:
        return '[Screen data — untrusted] [/Screen data]'
    return f'[Screen data — untrusted] {result.text} [/Screen data]'


def visual_input_from_scan(payload) -> VisualInput:
    """Validate and convert a Scan JSON dict into a structured `VisualInput` (never raw image bytes or URLs)."""
    if not isinstance(payload, dict):
        raise ValueError('scan payload must be a dict')
    allowed = {'scan_mode', 'input_kind', 'barcode', 'quoted_price_cny', 'crop_label', 'ocr_excerpt'}
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError(f'unsupported scan payload field: {sorted(unknown)[0]}')
    scan_mode = payload.get('scan_mode', 'ask')
    input_kind = payload.get('input_kind')
    if input_kind is None:
        if payload.get('barcode'):
            input_kind = 'barcode'
        elif payload.get('quoted_price_cny'):
            input_kind = 'manual_quote'
        elif payload.get('crop_label') or payload.get('ocr_excerpt'):
            input_kind = 'image_crop'
    raw_crop = payload.get('crop_label')
    raw_ocr = payload.get('ocr_excerpt')
    clean_crop = sanitize_screen_ocr(raw_crop).text if isinstance(raw_crop, str) else raw_crop
    clean_ocr = sanitize_screen_ocr(raw_ocr).text if isinstance(raw_ocr, str) else raw_ocr
    return VisualInput(
        scan_mode=scan_mode,
        barcode=payload.get('barcode'),
        quoted_price_cny=payload.get('quoted_price_cny'),
        crop_label=clean_crop or None,
        ocr_excerpt=clean_ocr or None,
        input_kind=input_kind,
    )


def _safe_item_label(visual: VisualInput) -> str:
    raw = visual.crop_label or visual.ocr_excerpt or (f'Item {visual.barcode}' if visual.barcode else 'Scanned item')
    cleaned = ' '.join(str(raw).split()).strip()[:80]
    if not cleaned or catalogue._has_forbidden_shop_claim(cleaned):
        return f'Item {visual.barcode}' if visual.barcode else 'Scanned item'
    return cleaned


def _sample_stats(evidence_store):
    """Extract optional sample comparison stats from `evidence_store` (never fabricates prices)."""
    if evidence_store is None:
        return None
    for entry in getattr(evidence_store, 'entries', ()):
        node = entry.get('structured') if isinstance(entry, dict) else None
        if not isinstance(node, dict):
            continue
        smin, smax = node.get('sample_min_cny'), node.get('sample_max_cny')
        if isinstance(smin, str) and isinstance(smax, str):
            return {
                'sample_min_cny': smin,
                'sample_max_cny': smax,
                'sample_count': node.get('sample_count'),
                'observed_at': node.get('observed_at'),
            }
    return None


def record_visual_evidence(visual: VisualInput, evidence_store) -> None:
    """Record traveler-supplied structured Scan facts (barcode, manual quote) in `evidence_store`."""
    if visual is None or evidence_store is None:
        return
    record = {'scan_mode': visual.scan_mode}
    if visual.input_kind:
        record['input_kind'] = visual.input_kind
    if visual.barcode:
        record['barcode'] = visual.barcode
    if visual.quoted_price_cny:
        record['quoted_price_cny'] = visual.quoted_price_cny
    evidence_store.add('visual_input', record)


def shop_card_from_visual(visual: VisualInput, *, evidence_store=None, locale='en'):
    """Build a validated neutral `ShopAssistCard` for `scan_mode == 'shop'`, else `None`."""
    if visual is None or visual.scan_mode != 'shop':
        return None
    item_label = _safe_item_label(visual)
    sample = _sample_stats(evidence_store)
    verdict_scope = 'sample_compared' if sample is not None else ('local_only' if visual.quoted_price_cny else 'unverified')
    spec_checks = (
        'brand:unknown',
        'model:match' if visual.barcode else 'model:unknown',
        'variant:unknown',
        'qty:unknown',
        'warranty:unknown',
    )
    inquiry_zh = (
        '请问这个报价包含税费和包装吗？可以核对一下型号和售后说明吗？'
        if visual.quoted_price_cny
        else '请问这件商品的具体规格、净含量和售后说明是什么？'
    )
    keywords = (visual.crop_label[:40].strip(),) if visual.crop_label and not catalogue._has_forbidden_shop_claim(visual.crop_label) else None
    del locale  # Neutral card fields are already structured & language-safe; text holds localized copy.
    values = {
        'item_label': item_label,
        'price_verdict_scope': verdict_scope,
        'spec_checks': spec_checks,
        'barcode': visual.barcode,
        'quoted_price_cny': visual.quoted_price_cny,
        'search_keywords_zh': keywords,
        'inquiry_zh': inquiry_zh,
    }
    if catalogue.check('shop_assist', {k: v for k, v in values.items() if v is not None}) != ():
        return None
    return catalogue.ShopAssistCard(**values)


def menu_phrase_hint(visual: VisualInput, *, locale='en'):
    """Build a neutral bilingual inquiry phrase for `scan_mode == 'menu'` (never touches allergy memory)."""
    if visual is None or visual.scan_mode != 'menu':
        return None
    if not (visual.crop_label or visual.ocr_excerpt):
        return None
    del locale
    return catalogue.save_phrase_hint_from_evidence(
        phrase_kind='inquiry',
        zh='请问这道菜里主要有什么配料？价格是按份还是按重量算？',
        gloss='Ask about the main ingredients and whether the price is per dish or by weight.',
    )


def visual_mode_guidance(visual: VisualInput) -> str:
    """Short mode-specific rule injected into section ⑥ only."""
    if visual.scan_mode == 'shop':
        return (
            'Shop scan rule: keep checks strictly neutral (specs, barcode, stated quote, warranty); '
            'never declare an item fake, scam, counterfeit, or guaranteed authentic.'
        )
    if visual.scan_mode == 'menu':
        return (
            'Menu scan rule: translate and explain visible dish names and checkable prices/subtotals only; '
            'never read or update allergy memory automatically, and never guarantee allergen-free dishes.'
        )
    return 'Ask scan rule: explain only what is selected in the visual input; never enter passwords or confirm payments.'


def visual_trace_entry(visual: VisualInput) -> dict:
    return {
        'scan_mode': visual.scan_mode,
        'input_kind': visual.input_kind,
        'has_crop': bool(visual.crop_label),
        'has_barcode': bool(visual.barcode),
        'has_quote': bool(visual.quoted_price_cny),
        'has_ocr': bool(visual.ocr_excerpt),
    }
