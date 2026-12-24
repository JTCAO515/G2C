"""Pure functional zero-commission-bias ranking engine for ADR-0018 commerce.

Hard invariants (ADR-0018 §4.1):
  1. Ranking uses an allowlist-only NeutralCandidate projection; commercial yield fields
     (commission_rate, commission_bps, margin_bps, partner_priority, etc.) are stripped before
     scoring and can never enter _score_and_sort_neutral.
  2. When a free/direct official channel is suitable and reliable, it always ranks ahead of
     commercial agents or resellers.
  3. Changing any candidate's commission_rate (0% -> 80%) or margin_bps (0 -> 5000) produces
     a bit-for-bit identical ranking output.
  4. All user-visible text fields are validated against PII (passport, DOB, PAN, CVV).
"""
from __future__ import annotations

from dataclasses import InitVar, dataclass, field, fields
from datetime import date, datetime, timezone
import re
from typing import Any, Literal, Mapping, Sequence

from .orders.pii_guard import SensitiveDataError, assert_no_sensitive_data

# Explicit denylist documented & tested against NeutralCandidate; extraction is also allowlist-only.
FORBIDDEN_REVENUE_FIELDS: frozenset[str] = frozenset((
    'commission',
    'commission_rate',
    'commission_bps',
    'commission_pct',
    'commission_amount',
    'commission_amount_minor',
    'expected_commission',
    'expected_commission_minor',
    'confirmed_commission',
    'confirmed_commission_minor',
    'margin',
    'margin_bps',
    'margin_rate',
    'margin_amount',
    'margin_amount_minor',
    'markup',
    'markup_bps',
    'markup_rate',
    'partner_priority',
    'partner_boost',
    'partner_rank',
    'sponsor_rank',
    'sponsored',
    'is_sponsored',
    'is_promoted',
    'promoted',
    'boost_score',
    'kickback',
    'rebate',
    'rebate_bps',
    'affiliate_rate',
    'affiliate_commission',
    'revenue_share',
    'payout_bps',
    'cpa',
    'cpc',
    'ecpm',
    'yield_score',
))

_RELIABILITY_THRESHOLD_BPS = 7000
_CURRENCY_RE = re.compile(r'^[A-Z]{3}\Z', re.ASCII)
_DOB_KEY_RE = re.compile(
    r'(?i)(?:^|[_.\s-])(?:dob|date_of_birth|birth_?date|birthday)(?:$|[_.\s-])|出生日期|生日'
)
_DOB_LABEL_RE = re.compile(
    r'(?i)(?:\b(?:dob|date\s*of\s*birth|birth\s*date|birthday)\b|出生日期|生日)\s*[:=#：]?\s*'
    r'(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d{1,2}[-/]\d{1,2}[-/]\d{4})'
)
_CAMEL_BOUNDARY_1 = re.compile(r'([A-Z]+)([A-Z][a-z])')
_CAMEL_BOUNDARY_2 = re.compile(r'([a-z0-9])([A-Z])')


def _normalize_key(raw: str) -> str:
    stripped = raw.strip()
    snake = _CAMEL_BOUNDARY_2.sub(r'\1_\2', _CAMEL_BOUNDARY_1.sub(r'\1_\2', stripped))
    return snake.lower()


def assert_no_commerce_pii(value: Any, *, context: str = 'commerce_harness') -> None:
    """Reject passport/PAN/CVV (via pii_guard) plus DOB keys/labeled dates without echoing secrets."""
    assert_no_sensitive_data(value, context=context)
    if isinstance(value, str):
        if _DOB_LABEL_RE.search(value):
            raise SensitiveDataError(f'sensitive data forbidden in {context}: dob_detected')
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        decoded = bytes(value).decode('utf-8', errors='replace')
        if _DOB_LABEL_RE.search(decoded):
            raise SensitiveDataError(f'sensitive data forbidden in {context}: dob_detected')
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_str = str(key)
            if _DOB_KEY_RE.search(_normalize_key(key_str)) or _DOB_KEY_RE.search(key_str.lower()):
                raise SensitiveDataError(f'sensitive key forbidden in {context}: dob_key')
            assert_no_commerce_pii(key_str, context=context)
            assert_no_commerce_pii(item, context=f'{context}.{key_str.lower()}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_commerce_pii(item, context=context)


VerifiedStatus = Literal['verified', 'unknown']


@dataclass(frozen=True)
class NeutralCandidate:
    """Allowlist-only candidate projection containing zero revenue/commission fields."""

    candidate_id: str
    title: str
    seller_name: str
    supplier_id: str
    channel: str
    total_price_minor: int
    taxes_and_fees_minor: int
    currency: str
    is_official: bool = False
    is_partner: bool = False
    has_agent_markup: bool = False
    matches_requirements: bool = True
    available: bool = True
    reliability_bps: int = 8000
    refundable: bool = False
    verified_status: VerifiedStatus = 'unknown'
    verified_source: str | None = None
    verified_at: str | None = None
    quoted_at: str | None = None
    expires_at: str | None = None
    mor_entity: str | None = None
    cancellation_summary: str = ''
    tradeoff_tag: str = ''
    reference_now: InitVar[datetime | None] = field(default=None, kw_only=True)

    def __post_init__(self, reference_now: datetime | None) -> None:
        if not isinstance(self.candidate_id, str) or not self.candidate_id.strip():
            raise ValueError('candidate_id is required')
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError('title is required')
        if not isinstance(self.seller_name, str) or not self.seller_name.strip():
            raise ValueError('seller_name is required')
        if type(self.total_price_minor) is not int or self.total_price_minor < 0:
            raise ValueError('total_price_minor must be a non-negative integer')
        if type(self.taxes_and_fees_minor) is not int or self.taxes_and_fees_minor < 0:
            raise ValueError('taxes_and_fees_minor must be a non-negative integer')
        if self.taxes_and_fees_minor > self.total_price_minor:
            raise ValueError('taxes_and_fees_minor cannot exceed total_price_minor')
        if not isinstance(self.currency, str) or not _CURRENCY_RE.fullmatch(self.currency):
            raise ValueError('currency must be 3 uppercase ASCII ISO letters')
        if type(self.reliability_bps) is not int or not (0 <= self.reliability_bps <= 10000):
            raise ValueError('reliability_bps must be an integer in [0, 10000]')
        if self.verified_status not in ('verified', 'unknown'):
            raise ValueError("verified_status must be 'verified' or 'unknown'")

        ref_now = _normalize_reference_now(reference_now)
        if self.verified_at is not None and (not isinstance(self.verified_at, str) or self.verified_at.strip()):
            _validate_verified_at(self.verified_at, now=ref_now)

        effective_verified: VerifiedStatus = (
            'verified'
            if (
                self.verified_status == 'verified'
                and isinstance(self.verified_source, str)
                and self.verified_source.strip()
                and isinstance(self.verified_at, str)
                and self.verified_at.strip()
            )
            else 'unknown'
        )
        object.__setattr__(self, 'verified_status', effective_verified)
        if effective_verified == 'unknown':
            object.__setattr__(self, 'verified_source', None)
            object.__setattr__(self, 'verified_at', None)
        assert_no_commerce_pii(
            {
                'candidate_id': self.candidate_id,
                'title': self.title,
                'seller_name': self.seller_name,
                'supplier_id': self.supplier_id,
                'channel': self.channel,
                'currency': self.currency,
                'verified_source': self.verified_source or '',
                'verified_at': self.verified_at or '',
                'quoted_at': self.quoted_at or '',
                'expires_at': self.expires_at or '',
                'mor_entity': self.mor_entity or '',
                'cancellation_summary': self.cancellation_summary,
                'tradeoff_tag': self.tradeoff_tag,
            },
            context='ranking.neutral_candidate',
        )

    def to_dict(self, *, locale: str = 'en') -> dict[str, object]:
        partner_label = ('合作' if locale == 'zh' else 'Partner') if self.is_partner else None
        return {
            'candidate_id': self.candidate_id,
            'title': self.title,
            'seller_name': self.seller_name,
            'supplier_id': self.supplier_id,
            'channel': self.channel,
            'mor_entity': self.mor_entity,
            'total_price_minor': self.total_price_minor,
            'taxes_and_fees_minor': self.taxes_and_fees_minor,
            'currency': self.currency,
            'is_official': self.is_official,
            'is_partner': self.is_partner,
            'partner_label': partner_label,
            'has_agent_markup': self.has_agent_markup,
            'matches_requirements': self.matches_requirements,
            'available': self.available,
            'reliability_bps': self.reliability_bps,
            'refundable': self.refundable,
            'verified_status': self.verified_status,
            'verified_source': self.verified_source,
            'verified_at': self.verified_at,
            'quoted_at': self.quoted_at,
            'expires_at': self.expires_at,
            'cancellation_summary': self.cancellation_summary,
            'tradeoff_tag': self.tradeoff_tag,
        }


# Compile-time sanity check: NeutralCandidate must never define any forbidden revenue field.
_NEUTRAL_FIELD_NAMES = frozenset(f.name for f in fields(NeutralCandidate))
if _NEUTRAL_FIELD_NAMES & FORBIDDEN_REVENUE_FIELDS:  # pragma: no cover
    raise RuntimeError(
        f'NeutralCandidate leaked forbidden revenue fields: {sorted(_NEUTRAL_FIELD_NAMES & FORBIDDEN_REVENUE_FIELDS)}'
    )


def _normalize_reference_now(reference_now: datetime | None) -> datetime:
    if reference_now is None:
        return datetime.now(timezone.utc)
    if reference_now.tzinfo is None or reference_now.utcoffset() is None:
        raise ValueError('now must be timezone-aware')
    return reference_now.astimezone(timezone.utc)


def _validate_verified_at(raw: Any, *, now: datetime) -> None:
    if not isinstance(raw, str):
        raise ValueError('verified_at must be a valid ISO date or timezone-aware datetime')
    text = raw.strip()
    if not text:
        return
    if 'T' in text or 't' in text or ' ' in text or ':' in text:
        normalized = f'{text[:-1]}+00:00' if text.endswith(('Z', 'z')) else text
        try:
            parsed_dt = datetime.fromisoformat(normalized)
        except ValueError as exc:
            raise ValueError(f'verified_at is not a valid ISO datetime: {text!r}') from exc
        if parsed_dt.tzinfo is None or parsed_dt.utcoffset() is None:
            raise ValueError('verified_at datetime must be timezone-aware')
        if parsed_dt.astimezone(timezone.utc) > now:
            raise ValueError('verified_at cannot be in the future')
        return
    try:
        parsed_date = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f'verified_at is not a valid ISO date: {text!r}') from exc
    if parsed_date > now.date():
        raise ValueError('verified_at cannot be in the future')


def _is_forbidden_revenue_key(key: str) -> bool:
    norm = _normalize_key(key)
    lower = key.strip().lower()
    if norm in FORBIDDEN_REVENUE_FIELDS or lower in FORBIDDEN_REVENUE_FIELDS:
        return True
    return any(
        token in norm
        for token in (
            'commission',
            'margin_bps',
            'markup_bps',
            'partner_priority',
            'kickback',
            'revenue_share',
            'boost_score',
            'rebate',
            'sponsored',
            'promoted',
        )
    )


def _count_forbidden_revenue_keys(mapping: Mapping[Any, Any], _seen: set[int] | None = None) -> int:
    seen = set() if _seen is None else _seen
    obj_id = id(mapping)
    if obj_id in seen:
        return 0
    seen.add(obj_id)
    count = 0
    for key in mapping.keys():
        if _is_forbidden_revenue_key(str(key)):
            count += 1
            continue  # Never read forbidden key values.
        value = mapping.get(key)
        if isinstance(value, Mapping):
            count += _count_forbidden_revenue_keys(value, seen)
        elif isinstance(value, (list, tuple)):
            for elem in value:
                if isinstance(elem, Mapping):
                    count += _count_forbidden_revenue_keys(elem, seen)
    return count


def strip_revenue_fields(
    candidate: NeutralCandidate | Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> tuple[NeutralCandidate, int]:
    """Project a raw candidate mapping or NeutralCandidate strictly onto NeutralCandidate.

    Returns (neutral_candidate, stripped_revenue_field_count). Never reads or stores any
    commercial yield value.
    """
    if isinstance(candidate, NeutralCandidate):
        return candidate, 0
    if not isinstance(candidate, Mapping):
        raise TypeError('candidate must be a NeutralCandidate or Mapping')

    stripped_count = _count_forbidden_revenue_keys(candidate)

    # Pure allowlist extraction: forbidden yield values are never even indexed or read.
    def _get(name: str, default: Any = None) -> Any:
        if name in _NEUTRAL_FIELD_NAMES and not _is_forbidden_revenue_key(name):
            return candidate.get(name, default)
        return default

    def _require_int(name: str, default: int) -> int:
        if name not in candidate or _is_forbidden_revenue_key(name):
            return default
        value = _get(name)
        if type(value) is not int:
            raise ValueError(f'{name} must be an integer (got {type(value).__name__})')
        return value

    raw_currency = _get('currency', 'USD') if 'currency' in candidate else 'USD'
    if not isinstance(raw_currency, str) or not _CURRENCY_RE.fullmatch(raw_currency):
        raise ValueError('currency must be 3 uppercase ASCII ISO letters')

    raw_verified = _get('verified_status', 'unknown')
    verified_status: VerifiedStatus = 'verified' if raw_verified == 'verified' else 'unknown'
    neutral = NeutralCandidate(
        candidate_id=str(_get('candidate_id', '')),
        title=str(_get('title', '')),
        seller_name=str(_get('seller_name', '')),
        supplier_id=str(_get('supplier_id', '')),
        channel=str(_get('channel', 'unknown')),
        total_price_minor=_require_int('total_price_minor', 0),
        taxes_and_fees_minor=_require_int('taxes_and_fees_minor', 0),
        currency=raw_currency,
        is_official=bool(_get('is_official', False)),
        is_partner=bool(_get('is_partner', False)),
        has_agent_markup=bool(_get('has_agent_markup', False)),
        matches_requirements=bool(_get('matches_requirements', True)),
        available=bool(_get('available', True)),
        reliability_bps=_require_int('reliability_bps', 8000),
        refundable=bool(_get('refundable', False)),
        verified_status=verified_status,
        verified_source=_get('verified_source', None),
        verified_at=_get('verified_at', None),
        quoted_at=_get('quoted_at', None),
        expires_at=_get('expires_at', None),
        mor_entity=_get('mor_entity', None),
        cancellation_summary=str(_get('cancellation_summary', '') or ''),
        tradeoff_tag=str(_get('tradeoff_tag', '') or ''),
        reference_now=now,
    )
    return neutral, stripped_count


def _neutral_sort_key(candidate: NeutralCandidate) -> tuple[object, ...]:
    """Strictly traveler-centric deterministic sort key (zero commission/margin inputs)."""
    return (
        0 if candidate.matches_requirements else 1,
        0 if candidate.available else 1,
        0 if candidate.reliability_bps >= _RELIABILITY_THRESHOLD_BPS else 1,
        0 if (candidate.is_official and candidate.total_price_minor == 0 and not candidate.has_agent_markup) else 1,
        candidate.total_price_minor,
        0 if candidate.is_official else 1,
        0 if candidate.verified_status == 'verified' else 1,
        0 if not candidate.has_agent_markup else 1,
        -candidate.reliability_bps,
        0 if candidate.refundable else 1,
        candidate.candidate_id,
    )


def _score_and_sort_neutral(neutral_candidates: tuple[NeutralCandidate, ...]) -> tuple[NeutralCandidate, ...]:
    """Pure ranking core operating exclusively on NeutralCandidate tuples."""
    currencies = sorted({c.currency for c in neutral_candidates})
    if len(currencies) > 1:
        raise ValueError(
            f'cannot rank mixed currencies directly ({", ".join(currencies)}); '
            'all candidates must share one currency or be converted using a unified FX rate first'
        )
    return tuple(sorted(neutral_candidates, key=_neutral_sort_key))


def rank_offers(
    candidates: Sequence[NeutralCandidate | Mapping[str, Any]],
    *,
    now: datetime | None = None,
) -> tuple[NeutralCandidate, ...]:
    """Rank offers purely on traveler fit, availability, reliability, official neutrality & price."""
    projected: list[NeutralCandidate] = []
    for item in candidates:
        neutral, _ = strip_revenue_fields(item, now=now)
        projected.append(neutral)
    return _score_and_sort_neutral(tuple(projected))


def _difference_reason(primary: NeutralCandidate, alt: NeutralCandidate) -> str | None:
    reasons: list[str] = []
    if alt.is_official != primary.is_official:
        reasons.append('official_vs_partner')
    if alt.refundable and not primary.refundable:
        reasons.append('refundable_option')
    elif not alt.refundable and primary.refundable:
        reasons.append('lower_flexibility')
    if alt.verified_status != primary.verified_status:
        reasons.append('verification_status')
    if alt.tradeoff_tag and alt.tradeoff_tag != primary.tradeoff_tag:
        reasons.append(f'tradeoff:{alt.tradeoff_tag}')
    if alt.supplier_id != primary.supplier_id:
        reasons.append('different_supplier')
    if alt.channel != primary.channel:
        reasons.append('different_channel')
    if alt.reliability_bps != primary.reliability_bps:
        reasons.append('reliability_tradeoff')
    if alt.total_price_minor != primary.total_price_minor:
        reasons.append('price_difference')
    return reasons[0] if reasons else None


@dataclass(frozen=True)
class RankingResult:
    ordered: tuple[NeutralCandidate, ...]
    primary: NeutralCandidate | None
    alternative: NeutralCandidate | None
    alternative_difference_reason: str | None
    stripped_revenue_fields_count: int
    neutrality_invariant: str = 'zero_commission_bias'

    def to_dict(self, *, locale: str = 'en') -> dict[str, object]:
        return {
            'neutrality_invariant': self.neutrality_invariant,
            'stripped_revenue_fields_count': self.stripped_revenue_fields_count,
            'primary': self.primary.to_dict(locale=locale) if self.primary is not None else None,
            'alternative': self.alternative.to_dict(locale=locale) if self.alternative is not None else None,
            'alternative_difference_reason': self.alternative_difference_reason,
            'ordered_ids': [c.candidate_id for c in self.ordered],
            'ordered': [c.to_dict(locale=locale) for c in self.ordered],
        }


def select_primary_and_alternative(
    candidates: Sequence[NeutralCandidate | Mapping[str, Any]],
    *,
    now: datetime | None = None,
) -> RankingResult:
    """Rank neutrally and pick a primary offer plus the top meaningfully distinct alternative."""
    projected: list[NeutralCandidate] = []
    stripped_total = 0
    for item in candidates:
        neutral, stripped = strip_revenue_fields(item, now=now)
        projected.append(neutral)
        stripped_total += stripped

    ordered = _score_and_sort_neutral(tuple(projected))
    if not ordered:
        return RankingResult(
            ordered=(),
            primary=None,
            alternative=None,
            alternative_difference_reason=None,
            stripped_revenue_fields_count=stripped_total,
        )

    primary = ordered[0]
    alternative: NeutralCandidate | None = None
    diff_reason: str | None = None
    for candidate in ordered[1:]:
        is_distinct = (
            candidate.supplier_id != primary.supplier_id
            or candidate.channel != primary.channel
            or candidate.is_official != primary.is_official
            or candidate.refundable != primary.refundable
            or candidate.verified_status != primary.verified_status
            or (bool(candidate.tradeoff_tag) and candidate.tradeoff_tag != primary.tradeoff_tag)
            or candidate.total_price_minor != primary.total_price_minor
        )
        if is_distinct:
            alternative = candidate
            diff_reason = _difference_reason(primary, candidate)
            break

    return RankingResult(
        ordered=ordered,
        primary=primary,
        alternative=alternative,
        alternative_difference_reason=diff_reason,
        stripped_revenue_fields_count=stripped_total,
    )
