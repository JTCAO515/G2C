"""Native Scan `visual_input` adapter for the `lio_harness` main loop (#3589 Milestone C).

Supports `image_crop`, `barcode`, and `manual_quote` structured Scan payloads across `ask`, `menu`, and `shop`:
- Closes the `shop_assist` -> `blocks.1 shop_card` loop with neutral verification checkpoints only (never `url`,
  `is_fake`, `is_scam`, or `authenticity` claims).
- Closes the `menu` loop with safe dish-explanation context and optional `save_phrase_hint` inquiry card while
  never silently reading or writing dietary/allergy memory.
- Reuses `cards.ShopAssistCard`, `cards.SavePhraseHintCard`, and `blocks.1`; introduces zero third-party UI SDKs.

Pure and regex-free (respects the `lio_harness` single-table rule).
"""
from . import cards as catalogue
from .data import VisualInput

INPUT_KINDS = ('image_crop', 'barcode', 'manual_quote')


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
    return VisualInput(
        scan_mode=scan_mode,
        barcode=payload.get('barcode'),
        quoted_price_cny=payload.get('quoted_price_cny'),
        crop_label=payload.get('crop_label'),
        ocr_excerpt=payload.get('ocr_excerpt'),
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
