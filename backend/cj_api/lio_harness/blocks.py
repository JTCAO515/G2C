"""Unified declarative block-based rich answer protocol (`blocks.1`, additive `LIO-answer-rich.3`; #3588 Milestone B).

Consolidates `rich.show`, `rich.cards`, `rich.entities`, and trip diff cards into one ordered, strongly-validated
block array while keeping `cards.1` / `Reply.cards` / `LIO-answer-rich.1` & `.2` 100% backward compatible.

Pure and regex-free (respecting the `lio_harness` single-table rule: only `intents.py` and `checks.py` import `re`).

Orchestration red lines enforced in code:
- Plain text sufficiency: plain-text turns emit only a `text` block (no gratuitous cards).
- At most one primary visual card per turn (`media_pick_card` / `driver_action_card` / `shop_card` / `trip_diff_card`).
- Trip diff coexistence: `trip_diff_card` may coexist with `text`, `inline_tool_action`, and non-primary `legacy_card`.
- Models never invent deep links, URLs, prices, or verification badges: actions use closed enums only, `media_key`
  accepts safe asset keys only, and `verified_status == 'verified'` / prices are cross-checked against `EvidenceStore`
  when provided.
"""
from dataclasses import dataclass, fields as _dataclass_fields
from decimal import Decimal, InvalidOperation
import json

from . import cards as catalogue

VERSION = 'blocks.1'
RICH_VERSION = 'LIO-answer-rich.3'
PREFIX = 'lio_blocks:'
MAX_EFFECT_BYTES = 8192
MAX_BLOCKS = 8
MAX_PRIMARY_CARDS = 1
MAX_LEAD_CHARS = 160
MAX_BODY_CHARS = 4000
MAX_ENTITY_REFS = 32
MAX_MEDIA_KEY_CHARS = 128
MAX_ASSET_ID_CHARS = 64
MAX_TRIP_CHANGES = 8
MAX_SAMPLE_COUNT = 100000

SUBJECT_KINDS = ('place', 'city', 'gift')
SHOP_MODES = ('price_compare', 'similar_items')
TRIP_DIFF_OPS = ('add', 'remove', 'move', 'replace')
TRIP_DIFF_STATUSES = ('proposed', 'confirmed')

MEDIA_PICK_ACTIONS = (
    'preview_itinerary',
    'compare_alternative',
    'save_to_cards',
    'open_place',
    'get_a_ride',
    'face_to_face',
)
DRIVER_PRIMARY_ACTIONS = ('show_fullscreen',)
DRIVER_SECONDARY_ACTIONS = ('play_audio', 'get_a_ride')
SHOP_ACTIONS = ('compare_prices', 'ask_seller', 'see_similar', 'copy_chinese_name', 'scan_tag')
TRIP_DIFF_ACTIONS = ('preview_itinerary', 'confirm_change', 'discard_change')
MEMORY_TOAST_SCOPES = ('journey', 'long_term')
MEMORY_TOAST_SUBJECTS = ('self', 'companion', 'gift_recipient')
MEMORY_TOAST_ACTIONS = ('undo', 'dismiss')
INLINE_TOOL_ACTIONS = (
    'scan_tag',
    'save_to_cards',
    'face_to_face',
    'preview_itinerary',
    'get_a_ride',
    'compare_prices',
)
LEGACY_CARD_KINDS = ('source', 'steps', 'local_help', 'allergy_offer', 'ask', 'save_phrase_hint')
PRIMARY_VISUAL_TYPES = frozenset(('media_pick_card', 'driver_action_card', 'shop_card', 'trip_diff_card'))
BLOCK_TYPES = (
    'text',
    'media_pick_card',
    'driver_action_card',
    'shop_card',
    'trip_diff_card',
    'inline_tool_action',
    'memory_toast',
    'legacy_card',
)
_LEGACY_TOOL_ACTION_MAP = {
    'taxi': 'get_a_ride',
    'ride': 'get_a_ride',
    'metro': 'preview_itinerary',
    'transport': 'preview_itinerary',
    'shop': 'compare_prices',
    'scan': 'scan_tag',
}
_SAFE_KEY_CHARS = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-./')
_SAFE_ID_CHARS = frozenset('abcdefghijklmnopqrstuvwxyz0123456789_-')


def _is_safe_id(value, *, subject_kind='place'):
    if not isinstance(value, str) or not value or len(value) > MAX_ASSET_ID_CHARS or not value.isascii():
        return False
    if subject_kind == 'place':
        return catalogue._place_id(value)
    return value[0].isalnum() and all(ch in _SAFE_ID_CHARS for ch in value)


def _is_safe_media_key(value):
    if not isinstance(value, str) or not value or len(value) > MAX_MEDIA_KEY_CHARS or not value.isascii():
        return False
    if '://' in value or '..' in value or value.startswith('/') or value.endswith('/'):
        return False
    if not all(ch in _SAFE_KEY_CHARS for ch in value):
        return False
    return all(part and part not in ('.', '..') for part in value.split('/'))


def _line_ok(value, max_chars):
    return catalogue._line_problem(value, catalogue.Field('f', True, max_chars)) is None


def _body_ok(value, max_chars=MAX_BODY_CHARS):
    if not isinstance(value, str) or not value.strip() or len(value) > max_chars:
        return False
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        return False
    return True


def _check_actions(values, allowed, field_name='actions'):
    if values is None:
        return ()
    if not isinstance(values, (list, tuple)):
        return (f'block:type:{field_name}',)
    if len(values) > len(allowed):
        return (f'block:count:{field_name}',)
    if any(not isinstance(item, str) or item not in allowed for item in values):
        return (f'block:not_allowed:{field_name}',)
    if len(set(values)) != len(values):
        return (f'block:duplicate:{field_name}',)
    return ()


def _decimal_or_none(value):
    if not isinstance(value, str) or not catalogue._price_cny(value):
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def _check_entity_refs(refs, body_len=None):
    if refs is None:
        return ()
    if not isinstance(refs, (list, tuple)):
        return ('block:type:entity_refs',)
    if len(refs) > MAX_ENTITY_REFS:
        return ('block:count:entity_refs',)
    prev_end = 0
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) != {'start', 'end', 'place_id'}:
            return ('block:not_allowed:entity_refs',)
        start, end, place_id = ref['start'], ref['end'], ref['place_id']
        if type(start) is not int or type(end) is not int or start < prev_end or end <= start:
            return ('block:not_allowed:entity_refs',)
        if body_len is not None and end > body_len:
            return ('block:not_allowed:entity_refs',)
        if not isinstance(place_id, str) or not catalogue._place_id(place_id):
            return ('block:not_allowed:entity_refs',)
        prev_end = end
    return ()


def _check_trip_changes(changes):
    if not isinstance(changes, (list, tuple)):
        return ('block:type:changes',)
    if not 1 <= len(changes) <= MAX_TRIP_CHANGES:
        return ('block:count:changes',)
    allowed_keys = {'op', 'label', 'day_label', 'detail'}
    for item in changes:
        if not isinstance(item, dict):
            return ('block:type:changes',)
        unknown = set(item) - allowed_keys
        if unknown:
            return (f'block:unknown_field:{sorted(unknown)[0]}',)
        if item.get('op') not in TRIP_DIFF_OPS:
            return ('block:not_allowed:changes',)
        if not _line_ok(item.get('label'), 80):
            return ('block:not_allowed:changes',)
        if 'day_label' in item and item['day_label'] is not None and not _line_ok(item['day_label'], 32):
            return ('block:not_allowed:changes',)
        if 'detail' in item and item['detail'] is not None and not _line_ok(item['detail'], 120):
            return ('block:not_allowed:changes',)
    return ()


@dataclass(frozen=True)
class TextBlock:
    body: str
    lead: str | None = None
    entity_refs: tuple | None = None
    type: str = 'text'


@dataclass(frozen=True)
class MediaPickCardBlock:
    subject_kind: str
    primary_id: str
    primary_reason_keys: tuple
    tradeoff: str
    verified_status: str
    title: str | None = None
    subtitle: str | None = None
    media_key: str | None = None
    alt_id: str | None = None
    alt_when: str | None = None
    actions: tuple = ()
    type: str = 'media_pick_card'


@dataclass(frozen=True)
class DriverActionCardBlock:
    destination_zh: str
    address_zh: str | None = None
    landmark: str | None = None
    pickup_note: str | None = None
    gloss: str | None = None
    eyebrow: str | None = None
    media_key: str | None = None
    primary_action: str = 'show_fullscreen'
    secondary_actions: tuple = ('play_audio', 'get_a_ride')
    type: str = 'driver_action_card'


@dataclass(frozen=True)
class ShopCardBlock:
    mode: str
    item_label: str
    price_verdict_scope: str
    spec_checks: tuple
    barcode: str | None = None
    quoted_price_cny: str | None = None
    sample_min_cny: str | None = None
    sample_max_cny: str | None = None
    sample_count: int | None = None
    observed_at: str | None = None
    media_key: str | None = None
    search_keywords_zh: tuple | None = None
    inquiry_zh: str | None = None
    size_unconfirmed: bool = False
    actions: tuple = ()
    type: str = 'shop_card'


@dataclass(frozen=True)
class TripDiffCardBlock:
    summary: str
    changes: tuple
    status: str = 'proposed'
    actions: tuple = ('preview_itinerary', 'confirm_change', 'discard_change')
    type: str = 'trip_diff_card'


@dataclass(frozen=True)
class InlineToolActionBlock:
    action: str
    label: str | None = None
    target_id: str | None = None
    type: str = 'inline_tool_action'


@dataclass(frozen=True)
class MemoryToastBlock:
    """Lightweight non-primary in-chat memory update toast with Undo / Dismiss (#3589 Milestone C)."""
    toast_id: str
    summary: str
    scope: str = 'long_term'
    subject: str = 'self'
    actions: tuple = ('undo', 'dismiss')
    type: str = 'memory_toast'


@dataclass(frozen=True)
class LegacyCardBlock:
    card: dict
    type: str = 'legacy_card'


_BLOCK_FIELDS = {
    'text': frozenset(('body', 'lead', 'entity_refs')),
    'media_pick_card': frozenset((
        'subject_kind', 'primary_id', 'title', 'subtitle', 'media_key',
        'primary_reason_keys', 'tradeoff', 'alt_id', 'alt_when', 'verified_status', 'actions',
    )),
    'driver_action_card': frozenset((
        'destination_zh', 'address_zh', 'landmark', 'pickup_note', 'gloss', 'eyebrow',
        'media_key', 'primary_action', 'secondary_actions',
    )),
    'shop_card': frozenset((
        'mode', 'item_label', 'price_verdict_scope', 'spec_checks', 'barcode',
        'quoted_price_cny', 'sample_min_cny', 'sample_max_cny', 'sample_count', 'observed_at',
        'media_key', 'search_keywords_zh', 'inquiry_zh', 'size_unconfirmed', 'actions',
    )),
    'trip_diff_card': frozenset(('summary', 'changes', 'status', 'actions')),
    'inline_tool_action': frozenset(('action', 'label', 'target_id')),
    'memory_toast': frozenset(('toast_id', 'summary', 'scope', 'subject', 'actions')),
    'legacy_card': frozenset(('card',)),
}


def block_to_dict(block):
    """Serialize one block dataclass or dict into a compact wire dict (omitting `None` optionals)."""
    if isinstance(block, dict):
        return {k: v for k, v in block.items() if v is not None}
    btype = getattr(block, 'type', None)
    out = {'type': btype}
    for f in _dataclass_fields(block):
        if f.name == 'type':
            continue
        val = getattr(block, f.name)
        if val is None:
            continue
        if isinstance(val, tuple):
            if btype in ('media_pick_card', 'driver_action_card', 'shop_card', 'trip_diff_card') and f.name in ('actions', 'secondary_actions') and not val:
                continue
            out[f.name] = [dict(item) if isinstance(item, dict) else item for item in val]
        elif isinstance(val, dict):
            out[f.name] = dict(val)
        else:
            out[f.name] = val
    return out


def _as_type_and_values(block):
    if isinstance(block, dict):
        btype = block.get('type')
        return btype, {k: v for k, v in block.items() if k != 'type'}
    btype = getattr(block, 'type', None)
    if btype not in _BLOCK_FIELDS:
        return btype, {}
    return btype, {f.name: getattr(block, f.name) for f in _dataclass_fields(block) if f.name != 'type'}


def check_block(block, *, evidence_store=None):
    """Validate one `blocks.1` block. Returns tuple of problem codes (`()` when valid)."""
    try:
        btype, values = _as_type_and_values(block)
    except Exception:
        return ('block:unreadable',)
    if btype not in _BLOCK_FIELDS:
        return ('block:unknown_type',)
    problems = [f'block:unknown_field:{k}' for k in sorted(values) if k not in _BLOCK_FIELDS[btype]]
    if problems:
        return tuple(problems)

    if btype == 'text':
        body = values.get('body')
        if not _body_ok(body):
            problems.append('block:not_allowed:body')
        lead = values.get('lead')
        if lead is not None and not _line_ok(lead, MAX_LEAD_CHARS):
            problems.append('block:not_allowed:lead')
        body_len = len(body) if isinstance(body, str) else None
        problems.extend(_check_entity_refs(values.get('entity_refs'), body_len=body_len))
        return tuple(problems)

    if btype == 'media_pick_card':
        subject_kind = values.get('subject_kind')
        if subject_kind not in SUBJECT_KINDS:
            return ('block:not_allowed:subject_kind',)
        primary_id = values.get('primary_id')
        if not _is_safe_id(primary_id, subject_kind=subject_kind):
            problems.append('block:not_allowed:primary_id')
        for opt_name in ('title', 'subtitle'):
            opt_val = values.get(opt_name)
            if opt_val is not None and not _line_ok(opt_val, 80):
                problems.append(f'block:not_allowed:{opt_name}')
        media_key = values.get('media_key')
        if media_key is not None and not _is_safe_media_key(media_key):
            problems.append('block:not_allowed:media_key')
        reasons = values.get('primary_reason_keys')
        if not isinstance(reasons, (list, tuple)) or not 1 <= len(reasons) <= 2:
            problems.append('block:count:primary_reason_keys')
        elif any(not _line_ok(r, 80) for r in reasons):
            problems.append('block:not_allowed:primary_reason_keys')
        elif len(set(reasons)) != len(reasons):
            problems.append('block:duplicate:primary_reason_keys')
        if not _line_ok(values.get('tradeoff'), 80):
            problems.append('block:not_allowed:tradeoff')
        alt_id = values.get('alt_id')
        alt_when = values.get('alt_when')
        if alt_id is not None:
            if not _is_safe_id(alt_id, subject_kind=subject_kind):
                problems.append('block:not_allowed:alt_id')
            elif alt_id == primary_id:
                problems.append('block:duplicate:alt_id')
        elif alt_when is not None:
            problems.append('block:missing:alt_id')
        if alt_when is not None and not _line_ok(alt_when, 80):
            problems.append('block:not_allowed:alt_when')
        status = values.get('verified_status')
        if status not in catalogue.VERIFIED_STATUSES:
            problems.append('block:not_allowed:verified_status')
        elif status == 'verified' and evidence_store is not None and not evidence_store.has_verified_status(primary_id):
            problems.append('block:unsourced_verified_status')
        problems.extend(_check_actions(values.get('actions'), MEDIA_PICK_ACTIONS))
        return tuple(problems)

    if btype == 'driver_action_card':
        card_values = {k: values.get(k) for k in ('destination_zh', 'address_zh', 'landmark', 'pickup_note')
                       if values.get(k) is not None}
        problems.extend(catalogue.check('driver', card_values))
        gloss = values.get('gloss')
        if gloss is not None and not _line_ok(gloss, 160):
            problems.append('block:not_allowed:gloss')
        eyebrow = values.get('eyebrow')
        if eyebrow is not None and not _line_ok(eyebrow, 40):
            problems.append('block:not_allowed:eyebrow')
        media_key = values.get('media_key')
        if media_key is not None and not _is_safe_media_key(media_key):
            problems.append('block:not_allowed:media_key')
        if values.get('primary_action', 'show_fullscreen') not in DRIVER_PRIMARY_ACTIONS:
            problems.append('block:not_allowed:primary_action')
        problems.extend(_check_actions(values.get('secondary_actions'), DRIVER_SECONDARY_ACTIONS, 'secondary_actions'))
        return tuple(problems)

    if btype == 'shop_card':
        if values.get('mode') not in SHOP_MODES:
            problems.append('block:not_allowed:mode')
        shop_values = {k: values[k] for k in (
            'item_label', 'price_verdict_scope', 'spec_checks',
            'barcode', 'quoted_price_cny', 'search_keywords_zh', 'inquiry_zh',
        ) if values.get(k) is not None}
        problems.extend(catalogue.check('shop_assist', shop_values))
        smin_raw, smax_raw = values.get('sample_min_cny'), values.get('sample_max_cny')
        if (smin_raw is None) != (smax_raw is None):
            problems.append('block:missing:sample_range')
        elif smin_raw is not None:
            smin, smax = _decimal_or_none(smin_raw), _decimal_or_none(smax_raw)
            if smin is None or smax is None or smin > smax:
                problems.append('block:not_allowed:sample_range')
        sample_count = values.get('sample_count')
        if sample_count is not None and (type(sample_count) is not int or not 1 <= sample_count <= MAX_SAMPLE_COUNT):
            problems.append('block:not_allowed:sample_count')
        observed_at = values.get('observed_at')
        if observed_at is not None and (not isinstance(observed_at, str) or not catalogue._date(observed_at)):
            problems.append('block:date:observed_at')
        media_key = values.get('media_key')
        if media_key is not None and not _is_safe_media_key(media_key):
            problems.append('block:not_allowed:media_key')
        size_unconfirmed = values.get('size_unconfirmed', False)
        if type(size_unconfirmed) is not bool:
            problems.append('block:type:size_unconfirmed')
        if evidence_store is not None:
            for price_field in ('quoted_price_cny', 'sample_min_cny', 'sample_max_cny'):
                price_val = values.get(price_field)
                if price_val is not None and not evidence_store.has_price(price_val):
                    problems.append(f'block:unsourced_price:{price_field}')
        problems.extend(_check_actions(values.get('actions'), SHOP_ACTIONS))
        return tuple(problems)

    if btype == 'trip_diff_card':
        if not _line_ok(values.get('summary'), 120):
            problems.append('block:not_allowed:summary')
        problems.extend(_check_trip_changes(values.get('changes')))
        if values.get('status', 'proposed') not in TRIP_DIFF_STATUSES:
            problems.append('block:not_allowed:status')
        problems.extend(_check_actions(values.get('actions'), TRIP_DIFF_ACTIONS))
        return tuple(problems)

    if btype == 'inline_tool_action':
        if values.get('action') not in INLINE_TOOL_ACTIONS:
            problems.append('block:not_allowed:action')
        label = values.get('label')
        if label is not None and not _line_ok(label, 40):
            problems.append('block:not_allowed:label')
        target_id = values.get('target_id')
        if target_id is not None and not (_is_safe_id(target_id, subject_kind='place') or _is_safe_id(target_id, subject_kind='city')):
            problems.append('block:not_allowed:target_id')
        return tuple(problems)

    if btype == 'memory_toast':
        toast_id = values.get('toast_id')
        if not _is_safe_id(toast_id, subject_kind='city'):
            problems.append('block:not_allowed:toast_id')
        if not _line_ok(values.get('summary'), 120):
            problems.append('block:not_allowed:summary')
        scope = values.get('scope')
        subject = values.get('subject')
        if scope not in MEMORY_TOAST_SCOPES:
            problems.append('block:not_allowed:scope')
        if subject not in MEMORY_TOAST_SUBJECTS:
            problems.append('block:not_allowed:subject')
        if scope == 'long_term' and subject != 'self':
            problems.append('block:isolation:long_term_non_self')
        problems.extend(_check_actions(values.get('actions'), MEMORY_TOAST_ACTIONS))
        return tuple(problems)

    if btype == 'legacy_card':
        card = values.get('card')
        if not isinstance(card, dict):
            return ('block:type:card',)
        kind = card.get('kind')
        if kind not in LEGACY_CARD_KINDS:
            return ('block:not_allowed:card',)
        inner_values = {k: v for k, v in card.items() if k != 'kind'}
        problems.extend(catalogue.check(kind, inner_values))
        return tuple(problems)

    return ('block:unknown_type',)


def check(blocks, *, evidence_store=None):
    """Validate an ordered sequence of blocks. Returns tuple of `(index, codes)` for any offending block or invariant."""
    issues = []
    primary_count = 0
    if len(blocks) > MAX_BLOCKS:
        issues.append((-1, ('block:too_many',)))
    for idx, block in enumerate(blocks):
        problems = check_block(block, evidence_store=evidence_store)
        if problems:
            issues.append((idx, problems))
            continue
        btype = block.get('type') if isinstance(block, dict) else getattr(block, 'type', None)
        if btype in PRIMARY_VISUAL_TYPES:
            primary_count += 1
            if primary_count > MAX_PRIMARY_CARDS:
                issues.append((idx, ('block:too_many_primary',)))
    return tuple(issues)


def keep(blocks, *, evidence_store=None):
    """Filter blocks individually: `(kept, dropped)`. Enforces `MAX_PRIMARY_CARDS = 1` and `MAX_BLOCKS = 8`."""
    kept, dropped = [], []
    primary_seen = False
    for block in blocks:
        btype = block.get('type') if isinstance(block, dict) else getattr(block, 'type', None)
        problems = check_block(block, evidence_store=evidence_store)
        if not problems and btype in PRIMARY_VISUAL_TYPES and primary_seen:
            problems = ('block:too_many_primary',)
        if not problems and len(kept) >= MAX_BLOCKS:
            problems = ('block:too_many',)
        if problems:
            dropped.append((btype if isinstance(btype, str) else repr(btype), problems))
            continue
        if btype in PRIMARY_VISUAL_TYPES:
            primary_seen = True
        kept.append(block)
    return tuple(kept), dropped


def from_card(card, *, evidence_store=None):
    """Upgrade one validated `cards.1` card object into its `blocks.1` representation."""
    kind = getattr(card, 'kind', None)
    if kind is None:
        return None
    values = catalogue.values_of(card)
    if kind == 'pick_choice':
        primary_id = values['primary_id']
        meta = evidence_store.place_meta(primary_id) if evidence_store is not None else {}
        media_key = meta.get('media_key') if _is_safe_media_key(meta.get('media_key')) else None
        title = meta.get('title') if _line_ok(meta.get('title'), 80) else None
        subtitle = meta.get('subtitle') if _line_ok(meta.get('subtitle'), 80) else None
        status = values['verified_status']
        if status == 'verified' and evidence_store is not None and not evidence_store.has_verified_status(primary_id):
            status = 'unknown'
        actions = ('preview_itinerary', 'compare_alternative') if values.get('alt_id') else ('preview_itinerary',)
        return MediaPickCardBlock(
            subject_kind='place',
            primary_id=primary_id,
            title=title,
            subtitle=subtitle,
            media_key=media_key,
            primary_reason_keys=tuple(values['primary_reason_keys']),
            tradeoff=values['tradeoff'],
            alt_id=values.get('alt_id'),
            alt_when=values.get('alt_when'),
            verified_status=status,
            actions=actions,
        )
    if kind == 'driver':
        return DriverActionCardBlock(
            destination_zh=values['destination_zh'],
            address_zh=values.get('address_zh'),
            landmark=values.get('landmark'),
            pickup_note=values.get('pickup_note'),
            primary_action='show_fullscreen',
            secondary_actions=('play_audio', 'get_a_ride'),
        )
    if kind == 'shop_assist':
        quoted = values.get('quoted_price_cny')
        if quoted is not None and evidence_store is not None and not evidence_store.has_price(quoted):
            quoted = None
        mode = 'price_compare' if quoted is not None or values.get('price_verdict_scope') == 'sample_compared' else 'similar_items'
        actions = ('compare_prices', 'ask_seller') if mode == 'price_compare' else ('see_similar', 'copy_chinese_name')
        return ShopCardBlock(
            mode=mode,
            item_label=values['item_label'],
            price_verdict_scope=values['price_verdict_scope'],
            spec_checks=tuple(values['spec_checks']),
            barcode=values.get('barcode'),
            quoted_price_cny=quoted,
            search_keywords_zh=tuple(values['search_keywords_zh']) if values.get('search_keywords_zh') is not None else None,
            inquiry_zh=values.get('inquiry_zh'),
            actions=actions,
        )
    if kind in LEGACY_CARD_KINDS:
        plain = {'kind': kind}
        for field in catalogue.KINDS[kind].fields:
            val = values.get(field.name)
            if val is None or (val == '' and field.rule == 'masked'):
                continue
            plain[field.name] = list(val) if field.rule == 'lines' else val
        return LegacyCardBlock(card=plain)
    return None


def _split_lead(text, *, want_lead):
    stripped = (text or '').strip()
    if not stripped:
        return None, ''
    if not want_lead:
        return None, stripped
    # Split on first sentence terminator when there is a body after it; never fabricate text.
    for sep in ('\n\n', '\n'):
        if sep in stripped:
            first, rest = stripped.split(sep, 1)
            first, rest = first.strip(), rest.strip()
            if first and rest and _line_ok(first, MAX_LEAD_CHARS):
                return first, rest
    return None, stripped


def compose(
    text,
    *,
    cards=(),
    entities=(),
    trip_diff=None,
    inline_actions=(),
    memory_toasts=(),
    legacy_tool_cards=(),
    evidence_store=None,
    lead=None,
    trace=None,
    prefer_trip_diff=False,
):
    """Assemble an ordered, validated `blocks.1` tuple from reply text, `cards.1`, entities, trip diff, and tool hints.

    Plain text sufficiency: when no card, trip diff, entity ref, or inline action exists, returns `(TextBlock(body=...),)`.
    Primary slot rule: strictly <= 1 primary visual block (`media_pick_card` / `driver_action_card` / `shop_card` /
    `trip_diff_card`). `trip_diff_card` coexists cleanly with `text`, `inline_tool_action`, and `legacy_card`.
    """
    candidates = []
    entity_refs = tuple(entities) if entities else None
    has_structured = bool(cards or trip_diff is not None or inline_actions or memory_toasts or legacy_tool_cards)
    if (text or '').strip():
        chosen_lead, body = (lead, text.strip()) if lead is not None else _split_lead(text, want_lead=has_structured)
        if chosen_lead is not None and not _line_ok(chosen_lead, MAX_LEAD_CHARS):
            chosen_lead = None
        candidates.append(TextBlock(body=body, lead=chosen_lead, entity_refs=entity_refs))

    card_blocks = [block for card in cards if (block := from_card(card, evidence_store=evidence_store)) is not None]
    if trip_diff is not None and prefer_trip_diff:
        candidates.append(trip_diff)
        candidates.extend(card_blocks)
    else:
        candidates.extend(card_blocks)
        if trip_diff is not None:
            candidates.append(trip_diff)

    seen_actions = set()
    for action_block in inline_actions:
        if isinstance(action_block, InlineToolActionBlock):
            key = (action_block.action, action_block.target_id)
            if key not in seen_actions:
                seen_actions.add(key)
                candidates.append(action_block)
        elif isinstance(action_block, dict) and action_block.get('type') == 'inline_tool_action':
            key = (action_block.get('action'), action_block.get('target_id'))
            if key not in seen_actions:
                seen_actions.add(key)
                candidates.append(action_block)

    for tool_card in legacy_tool_cards:
        raw_kind = tool_card.get('kind') if isinstance(tool_card, dict) else getattr(tool_card, 'kind', None)
        mapped = _LEGACY_TOOL_ACTION_MAP.get(raw_kind)
        if mapped and (mapped, None) not in seen_actions:
            seen_actions.add((mapped, None))
            candidates.append(InlineToolActionBlock(action=mapped))

    seen_toasts = set()
    for toast in memory_toasts:
        if isinstance(toast, MemoryToastBlock):
            if toast.toast_id not in seen_toasts:
                seen_toasts.add(toast.toast_id)
                candidates.append(toast)
        elif isinstance(toast, dict) and toast.get('type') == 'memory_toast':
            tid = toast.get('toast_id')
            if isinstance(tid, str):
                if tid not in seen_toasts:
                    seen_toasts.add(tid)
                    candidates.append(toast)
            else:
                candidates.append(toast)

    kept, dropped = keep(candidates, evidence_store=evidence_store)
    if dropped and trace is not None:
        trace['blocks_dropped'] = [dict(type=btype, codes=list(codes)) for btype, codes in dropped]
    return kept


def is_plain_text_only(blocks):
    """True when `blocks` is empty or holds only a single bare `text` block (no lead, no entity_refs)."""
    if not blocks:
        return True
    if len(blocks) != 1:
        return False
    block = block_to_dict(blocks[0])
    return block.get('type') == 'text' and 'lead' not in block and 'entity_refs' not in block


def needs_blocks_effect(blocks, *, shown=None):
    """True when `blocks` carries structure beyond plain text and cards already encoded in `shown` (`lio_show:`).

    Avoids emitting a redundant `lio_blocks:` effect when `blocks` only repeats the answer text and wraps
    legacy cards verbatim from `lio_show:` (keeping single-`effect_committed` behavior for `allergy_offer`, `ask`,
    `local_help`, `steps`, `source`, and `save_phrase_hint`). Upgraded cards (`media_pick_card`,
    `driver_action_card`, `shop_card`), `trip_diff_card`, `inline_tool_action`, `text.entity_refs`, `text.lead`
    without `lio_show:`, and any `legacy_card` absent from `lio_show:` still return True.
    """
    if is_plain_text_only(blocks):
        return False
    decoded = catalogue.wire(shown) if shown else None
    shown_cards = [_dump(card) for card in (decoded['cards'] if decoded else ())]
    remaining = list(shown_cards)
    saw_text_lead = False
    for raw in blocks:
        block = block_to_dict(raw)
        btype = block.get('type')
        if btype == 'text':
            if block.get('entity_refs'):
                return True
            if block.get('lead') is not None:
                saw_text_lead = True
            continue
        if btype == 'legacy_card' and isinstance(block.get('card'), dict):
            key = _dump(block['card'])
            if key in remaining:
                remaining.remove(key)
                continue
            return True
        return True
    return saw_text_lead and not shown_cards


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def effect(blocks, *, evidence_store=None):
    """Encode validated blocks as a single `lio_blocks:` run effect (`<= 8192` bytes), or None when empty."""
    kept, _ = keep(blocks, evidence_store=evidence_store)
    if not kept:
        return None
    rows = [block_to_dict(block) for block in kept]
    value = PREFIX + _dump({'blocks': rows, 'version': VERSION})
    if len(value.encode('utf-8')) > MAX_EFFECT_BYTES:
        trimmed = []
        for row in rows:
            if row.get('type') == 'legacy_card' and isinstance(row.get('card'), dict) and row['card'].get('kind') == 'ask':
                row = {**row, 'card': {k: v for k, v in row['card'].items() if k != 'original'}}
            trimmed.append(row)
        value = PREFIX + _dump({'blocks': trimmed, 'version': VERSION})
    if len(value.encode('utf-8')) > MAX_EFFECT_BYTES:
        return None
    return value


def wire(value):
    """Decode and re-validate a stored `lio_blocks:` effect. Returns `{'version': 'blocks.1', 'blocks': [...]}` or None."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return None
    try:
        stored = json.loads(value[len(PREFIX):])
    except ValueError:
        return None
    if not isinstance(stored, dict) or stored.get('version') != VERSION or not isinstance(stored.get('blocks'), list):
        return None
    raw_blocks = [row for row in stored['blocks'] if isinstance(row, dict)]
    kept, _ = keep(raw_blocks)
    if not kept:
        return None
    return {'version': VERSION, 'blocks': [block_to_dict(block) for block in kept]}
