"""Login-free interactive shared trip snapshot (`/t/{short_id}`) with strict allowlist zero-PII redaction.

Hard privacy & safety invariants (fail-closed):
  1. Positive allowlist ONLY: only explicitly enumerated public trip/day/stop fields may enter
     a public share snapshot. Unknown keys are silently dropped (or rejected if sensitive).
  2. Zero-PII negative firewall (NFKC-normalized): strictly blocks and NEVER exports:
     - hotel room numbers (`room`, `rm`, `suite`, `房号`, `Room 1208`, `1208房`)
     - booking/flight PNRs & confirmation numbers (`pnr`, `booking_ref`, `confirmation_code`, `订单号`, `预订号`)
     - passport & national ID numbers (`passport`, `id_card`, `E12345678`, 18-digit CN ID)
     - phone numbers (`phone`, `mobile`, `+86 138...`, `13800138000`, `+1-415-...`)
     - email addresses (`email`, `alice@example.com`)
     - allergies, dietary restrictions, medical notes, personal memories, companion names, DOB, card PAN/CVV
  3. Defense-in-depth second pass: `assert_public_share_zero_pii()` verifies the final serialized
     snapshot BEFORE storage AND before serving.
  4. Owner-controlled lifecycle: `noindex: true` by default, 90-day expiry, instant owner revocation
     (revoked links return uniform 404 with `Cache-Control: private, no-store`).
  5. Universal Link clone URI: `https://go2china.space/t/{short_id}?action=clone`.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
import secrets
import threading
from typing import Any, Literal, Mapping, Sequence
import unicodedata

from .commerce.orders.pii_guard import find_sensitive_reason, is_dob_key

VoteReaction = Literal['upvote', 'swap']
ALLOWED_VOTE_REACTIONS: frozenset[str] = frozenset(('upvote', 'swap'))
ALLOWED_SHARE_LOCALES: frozenset[str] = frozenset(('en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de'))

_SHORT_ID_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'  # 30 chars; 13 chars -> 63.8 bits entropy
SHORT_ID_LENGTH = 13
SHORT_ID_RE = re.compile(r'^[a-z0-9]{10,16}$', re.ASCII)
_CITY_KEY_RE = re.compile(r'^CN_[0-9]{6}$', re.ASCII)
_TIME_SLOT_RE = re.compile(r'^[A-Za-z0-9:\-\s–—]{1,32}$')

FORBIDDEN_SHARE_KEY_TOKENS: tuple[str, ...] = (
    'room', 'suite', 'floor_room', '房号', '房间号', '客房号',
    'pnr', 'booking_ref', 'booking_code', 'booking_no', 'booking_number',
    'confirmation_code', 'confirmation_no', 'reservation_no', 'record_locator',
    'eticket', 'ticket_no', 'flight_booking', 'order_id', '订单号', '预订号',
    'passport', 'id_card', 'national_id', 'resident_id', 'ssn', '护照', '身份证',
    'phone', 'mobile', 'tel', 'whatsapp', 'wechat', 'wxid', '手机', '电话', '微信',
    'email', 'mail', '邮箱',
    'allerg', 'dietary', 'halal', 'kosher', 'vegan', 'vegetarian', 'gluten',
    'medical', 'medication', 'medicine', 'health', 'diagnosis', 'insulin', 'pregnant',
    '过敏', '病史', '用药', '忌口',
    'memory', 'memories', 'private_note', 'personal_note', 'guest_name', 'traveler_name',
    'companion_name', 'full_name', 'first_name', 'last_name', 'dob', 'birth',
    'card_number', 'pan', 'cvv', 'cvc', 'amount_paid', 'price_paid',
)

# Value-level PII detectors (run after NFKC normalization + stripping all Unicode Cf format chars).
_EMAIL_RE = re.compile(r'[^\s@<>\"\'(),;:]+@[^\s@<>\"\'(),;:]+\.[A-Za-z]{2,}')
_CN_ID_RE = re.compile(
    r'(?<![0-9])[1-8][0-9]{5}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9A-Za-z])'
)
_CN_MOBILE_RE = re.compile(r'(?<!\d)1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)')
_INTL_PHONE_RE = re.compile(
    r'(?:(?<!\w)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w)|'
    r'(?<!\w)(?:\+|00)\d{7,15}(?!\d))'
)
_US_PHONE_RE = re.compile(r'(?<!\d)(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)')
_ROOM_RE = re.compile(
    r'(?i)(?:(?<![A-Za-z0-9])(?:room|rm|suite|ste)\.?\s*(?:no\.?|number|#)?\s*[:=#：]?\s*\d{1,5}[A-Za-z]?(?![A-Za-z0-9])|'
    r'(?:房号|房间号|客房号|套房号|房间)\s*[:=#：]?\s*[A-Za-z0-9-]{1,10}|'
    r'(?<!\d)\d{3,5}\s*(?:号房|房|室)|'
    r'(?<![A-Za-z0-9])#\d{3,5}[A-Za-z]?(?![A-Za-z0-9]))'
)
_PNR_LABEL_RE = re.compile(
    r'(?i)(?:\b(?:pnr|record\s*locator|booking\s*(?:ref|code|no|number|#)|confirmation\s*(?:code|no|number|#)|e-?ticket)\b|'
    r'订单号|预订号|确认码)\s*[:=#：]?\s*[A-Za-z0-9-]{5,24}'
)
_BROAD_PASSPORT_RE = re.compile(
    r'(?i)(?:(?:\bpassport\b|护照(?:号|号码)?)\s*(?:no\.?|number|#)?\s*[:=#：]?\s*[A-Z0-9]{6,12}|'
    r'(?<![A-Za-z0-9])[A-Z][0-9]{8}(?![A-Za-z0-9])|'
    r'(?<![A-Za-z0-9])[A-Z]{2}[0-9]{7}(?![A-Za-z0-9]))'
)
_IBAN_RE = re.compile(r'(?i)(?<![A-Za-z0-9])[A-Z]{2}\d{2}[A-Z0-9]{11,30}(?![A-Za-z0-9])')
_ALLERGY_MEDICAL_VALUE_RE = re.compile(
    r'(?i)(?:\b(?:allerg(?:y|ic|ies|en)|anaphyla\w*|epipen|peanut\s*allerg\w*|shellfish\s*allerg\w*|'
    r'penicillin|insulin|diabetes|asthma|prescription|pregnant|halal|kosher|celiac|lactose|gluten|epilepsy)\b|'
    r'过敏|花生过敏|海鲜过敏|青霉素|胰岛素|处方药|病史|孕妇|清真|乳糖不耐受|哮喘|糖尿病|心脏病|癫痫|麸质)'
)


class TripSharePIIViolationError(ValueError):
    """Raised fail-closed when any forbidden PII is detected inside a public trip share payload."""


class TripShareValidationError(ValueError):
    """Raised when a trip share request is structurally invalid."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _nfkc_clean(text: str) -> str:
    """Normalize NFKC and strip ALL Unicode format/zero-width characters (category Cf)."""
    normalized = unicodedata.normalize('NFKC', text)
    return ''.join(ch for ch in normalized if unicodedata.category(ch) != 'Cf')


def _is_forbidden_share_key(key: str) -> bool:
    norm = _nfkc_clean(str(key)).strip().lower()
    if is_dob_key(norm):
        return True
    return any(tok in norm for tok in FORBIDDEN_SHARE_KEY_TOKENS)


def detect_share_pii_in_text(text: str) -> str | None:
    """Detect room numbers, PNRs, passports, IBANs, phones, emails, allergies/dietary/medical, cards, or CVVs."""
    if not isinstance(text, str) or not text:
        return None
    norm = _nfkc_clean(text)
    if _EMAIL_RE.search(norm):
        return 'email_detected'
    if _CN_ID_RE.search(norm):
        return 'cn_id_detected'
    if _CN_MOBILE_RE.search(norm) or _INTL_PHONE_RE.search(norm) or _US_PHONE_RE.search(norm):
        return 'phone_detected'
    if _ROOM_RE.search(norm):
        return 'room_number_detected'
    if _PNR_LABEL_RE.search(norm):
        return 'pnr_or_booking_ref_detected'
    if _IBAN_RE.search(norm):
        return 'iban_detected'
    if _BROAD_PASSPORT_RE.search(norm):
        return 'passport_detected'
    if _ALLERGY_MEDICAL_VALUE_RE.search(norm):
        return 'allergy_or_medical_detected'
    base_reason = find_sensitive_reason(norm)
    if base_reason is not None:
        return base_reason
    return None


def _clean_public_str(value: Any, *, field_name: str, max_len: int, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise TripShareValidationError(f'{field_name} is required')
        return None
    if not isinstance(value, str):
        raise TripShareValidationError(f'{field_name} must be a string')
    # P1-1: Scan full raw string BEFORE truncation so trailing PII past max_len can never hide.
    raw_full = _nfkc_clean(value.replace('\x00', ''))
    raw_pii = detect_share_pii_in_text(raw_full)
    if raw_pii is not None:
        raise TripSharePIIViolationError(f'PII forbidden in public trip share ({field_name}): {raw_pii}')
    cleaned = ' '.join(raw_full.split()).strip()
    if not cleaned:
        if required:
            raise TripShareValidationError(f'{field_name} must not be blank')
        return None
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    pii = detect_share_pii_in_text(cleaned)
    if pii is not None:
        raise TripSharePIIViolationError(f'PII forbidden in public trip share ({field_name}): {pii}')
    return cleaned


def assert_public_share_zero_pii(obj: Any, *, context: str = 'trip_share') -> None:
    """Second-pass recursive zero-PII audit over a sanitized trip share payload."""
    if isinstance(obj, str):
        reason = detect_share_pii_in_text(obj)
        if reason is not None:
            raise TripSharePIIViolationError(f'PII detected in {context}: {reason}')
        return
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            key_str = str(k)
            if _is_forbidden_share_key(key_str):
                raise TripSharePIIViolationError(f'forbidden PII key in {context}: {key_str}')
            assert_public_share_zero_pii(v, context=f'{context}.{key_str}')
        return
    if isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            assert_public_share_zero_pii(item, context=f'{context}[{idx}]')


def sanitize_trip_for_public_share(
    raw_trip: Mapping[str, Any],
    *,
    strict_reject_forbidden_keys: bool = False,
) -> dict[str, Any]:
    """Build a strictly allowlisted, zero-PII public trip snapshot from raw trip data.

    By default, non-allowlisted / private fields (room numbers, PNRs, passports, phones, emails,
    allergies, personal memories, order totals) are stripped out completely, while any PII leaked
    into an allowlisted public field (`title`, `name_en`, `notes_public`, etc.) fails closed with
    `TripSharePIIViolationError`. When `strict_reject_forbidden_keys=True`, even the presence of
    a forbidden key raises `TripSharePIIViolationError`.
    """
    if not isinstance(raw_trip, Mapping):
        raise TripShareValidationError('trip payload must be an object')

    if strict_reject_forbidden_keys:
        def _scan_keys(node: Any) -> None:
            if isinstance(node, Mapping):
                for k, v in node.items():
                    if _is_forbidden_share_key(str(k)):
                        raise TripSharePIIViolationError(f'forbidden PII key rejected: {k}')
                    _scan_keys(v)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    _scan_keys(item)
        _scan_keys(raw_trip)

    title = _clean_public_str(raw_trip.get('title'), field_name='title', max_len=120, required=True)
    raw_locale = str(raw_trip.get('locale') or 'en').strip().lower()
    locale = raw_locale if raw_locale in ALLOWED_SHARE_LOCALES else 'en'

    raw_city_keys = raw_trip.get('city_keys') or []
    if not isinstance(raw_city_keys, Sequence) or isinstance(raw_city_keys, (str, bytes)):
        raise TripShareValidationError('city_keys must be a list')
    city_keys: list[str] = []
    for ck in raw_city_keys[:20]:
        if isinstance(ck, str) and _CITY_KEY_RE.fullmatch(ck.strip()):
            if ck.strip() not in city_keys:
                city_keys.append(ck.strip())

    raw_days = raw_trip.get('days')
    if not isinstance(raw_days, list) or not raw_days or len(raw_days) > 30:
        raise TripShareValidationError('days must be a non-empty list of 1..30 days')

    sanitized_days: list[dict[str, Any]] = []
    for idx, day in enumerate(raw_days, start=1):
        if not isinstance(day, Mapping):
            raise TripShareValidationError(f'day {idx} must be an object')
        day_index = day.get('day_index', idx)
        if type(day_index) is not int or not (1 <= day_index <= 30):
            raise TripShareValidationError(f'invalid day_index at day {idx}')
        city_label = _clean_public_str(day.get('city_label'), field_name=f'days[{idx}].city_label', max_len=64)
        theme = _clean_public_str(day.get('theme'), field_name=f'days[{idx}].theme', max_len=120)

        raw_stops = day.get('stops') or []
        if not isinstance(raw_stops, list) or len(raw_stops) > 20:
            raise TripShareValidationError(f'days[{idx}].stops must be a list of <= 20 stops')

        sanitized_stops: list[dict[str, Any]] = []
        for s_idx, stop in enumerate(raw_stops, start=1):
            if not isinstance(stop, Mapping):
                raise TripShareValidationError(f'days[{idx}].stops[{s_idx}] must be an object')
            name_en = _clean_public_str(
                stop.get('name_en') or stop.get('name'),
                field_name=f'days[{idx}].stops[{s_idx}].name_en',
                max_len=120,
                required=True,
            )
            name_zh = _clean_public_str(
                stop.get('name_zh'),
                field_name=f'days[{idx}].stops[{s_idx}].name_zh',
                max_len=120,
            )
            place_id = _clean_public_str(
                stop.get('place_id'),
                field_name=f'days[{idx}].stops[{s_idx}].place_id',
                max_len=64,
            )
            area_label = _clean_public_str(
                stop.get('area_label'),
                field_name=f'days[{idx}].stops[{s_idx}].area_label',
                max_len=80,
            )
            category = _clean_public_str(
                stop.get('category'),
                field_name=f'days[{idx}].stops[{s_idx}].category',
                max_len=40,
            ) or 'sight'
            raw_slot = stop.get('time_slot')
            time_slot = None
            if raw_slot is not None:
                cleaned_slot = _clean_public_str(
                    raw_slot,
                    field_name=f'days[{idx}].stops[{s_idx}].time_slot',
                    max_len=32,
                )
                if cleaned_slot and _TIME_SLOT_RE.fullmatch(cleaned_slot):
                    time_slot = cleaned_slot
            public_address_zh = _clean_public_str(
                stop.get('public_address_zh'),
                field_name=f'days[{idx}].stops[{s_idx}].public_address_zh',
                max_len=160,
            )
            official_booking_rule = _clean_public_str(
                stop.get('official_booking_rule'),
                field_name=f'days[{idx}].stops[{s_idx}].official_booking_rule',
                max_len=240,
            )
            notes_public = _clean_public_str(
                stop.get('notes_public'),
                field_name=f'days[{idx}].stops[{s_idx}].notes_public',
                max_len=280,
            )
            official_only = bool(stop.get('official_only', False))
            sanitized_stops.append({
                'stop_index': s_idx,
                'place_id': place_id,
                'name_en': name_en,
                'name_zh': name_zh,
                'area_label': area_label,
                'category': category,
                'time_slot': time_slot,
                'public_address_zh': public_address_zh,
                'official_only': official_only,
                'official_booking_rule': official_booking_rule,
                'notes_public': notes_public,
            })

        sanitized_days.append({
            'day_index': day_index,
            'city_label': city_label,
            'theme': theme,
            'stops': sanitized_stops,
        })

    snapshot = {
        'schema': 'G2C-trip-share.1',
        'title': title,
        'locale': locale,
        'city_keys': city_keys,
        'days_count': len(sanitized_days),
        'days': sanitized_days,
        'privacy_policy': 'strict_allowlist_zero_pii',
    }
    # Second-pass defense-in-depth audit on the exact serialized output.
    assert_public_share_zero_pii(snapshot, context='trip_share.snapshot')
    serialized = json.dumps(snapshot, ensure_ascii=False)
    pii_serialized = detect_share_pii_in_text(serialized)
    if pii_serialized is not None:
        raise TripSharePIIViolationError(f'serialized public trip share tripped PII guard: {pii_serialized}')
    return snapshot


def _generate_short_id(length: int = SHORT_ID_LENGTH) -> str:
    for _ in range(32):
        candidate = ''.join(secrets.choice(_SHORT_ID_ALPHABET) for _ in range(length))
        if detect_share_pii_in_text(candidate) is None:
            return candidate
    return 't' + ''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz') for _ in range(length - 1))


@dataclass(frozen=True)
class SharedTripSnapshot:
    short_id: str
    owner_user_id: str
    sharer_ref_token: str
    payload: Mapping[str, Any]
    noindex: bool
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    view_count: int = 0
    votes: Mapping[str, Mapping[str, int]] = field(default_factory=dict)

    def is_accessible(self, now: datetime | None = None) -> bool:
        current = _utc_now() if now is None else now
        return self.revoked_at is None and current < self.expires_at

    @property
    def share_url(self) -> str:
        return f'https://go2china.space/t/{self.short_id}'

    @property
    def universal_link_clone_url(self) -> str:
        return f'https://go2china.space/t/{self.short_id}?action=clone&ref={self.sharer_ref_token}'

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'short_id': self.short_id,
            'share_url': self.share_url,
            'universal_link_clone_url': self.universal_link_clone_url,
            'sharer_ref_token': self.sharer_ref_token,
            'noindex': self.noindex,
            'created_at': self.created_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'view_count': self.view_count,
            'votes': {k: dict(v) for k, v in self.votes.items()},
            'trip': dict(self.payload),
        }


class InMemoryTripShareRepository:
    """Thread-safe public shared trip store with strict allowlist redaction, instant revocation, and OOM bounds."""

    is_persistent: bool = False

    def __init__(
        self,
        *,
        ref_hmac_secret: bytes | None = None,
        max_entries: int = 10_000,
        max_voter_dedupe: int = 50_000,
    ) -> None:
        self._lock = threading.RLock()
        self._max_entries = max(16, int(max_entries))
        self._max_voter_dedupe = max(64, int(max_voter_dedupe))
        self._by_id: dict[str, SharedTripSnapshot] = {}
        self._voter_dedupe: set[tuple[str, str, str]] = set()
        self._voter_dedupe_order: deque[tuple[str, str, str]] = deque()
        self._ref_secret = ref_hmac_secret or secrets.token_bytes(32)

    def _evict_stale_shares_locked(self, now: datetime) -> None:
        if len(self._by_id) < self._max_entries:
            return
        stale = [sid for sid, snap in self._by_id.items() if not snap.is_accessible(now)]
        for sid in stale:
            self._by_id.pop(sid, None)
        while len(self._by_id) >= self._max_entries:
            oldest = next(iter(self._by_id))
            self._by_id.pop(oldest, None)

    def _record_dedupe_locked(self, key: tuple[str, str, str]) -> bool:
        if key in self._voter_dedupe:
            return False
        while len(self._voter_dedupe) >= self._max_voter_dedupe and self._voter_dedupe_order:
            evicted = self._voter_dedupe_order.popleft()
            self._voter_dedupe.discard(evicted)
        self._voter_dedupe.add(key)
        self._voter_dedupe_order.append(key)
        return True

    def _sharer_ref(self, owner_user_id: str, short_id: str) -> str:
        return hmac.new(
            self._ref_secret,
            f'g2c-share-ref:{owner_user_id}:{short_id}'.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()[:16]

    def create_share(
        self,
        *,
        owner_user_id: str,
        raw_trip: Mapping[str, Any],
        ttl_days: int = 90,
        noindex: bool = True,
        strict_reject_forbidden_keys: bool = False,
        now: datetime | None = None,
    ) -> SharedTripSnapshot:
        clean_owner = (owner_user_id or '').strip()
        if not clean_owner:
            raise TripShareValidationError('owner_user_id is required')
        if type(ttl_days) is not int or not (1 <= ttl_days <= 180):
            raise TripShareValidationError('ttl_days must be between 1 and 180')
        sanitized = sanitize_trip_for_public_share(
            raw_trip,
            strict_reject_forbidden_keys=strict_reject_forbidden_keys,
        )
        stamp = _utc_now() if now is None else now
        with self._lock:
            self._evict_stale_shares_locked(stamp)
            short_id = _generate_short_id(SHORT_ID_LENGTH)
            while short_id in self._by_id:
                short_id = _generate_short_id(SHORT_ID_LENGTH)
            snap = SharedTripSnapshot(
                short_id=short_id,
                owner_user_id=clean_owner,
                sharer_ref_token=self._sharer_ref(clean_owner, short_id),
                payload=sanitized,
                noindex=bool(noindex),
                created_at=stamp,
                expires_at=stamp + timedelta(days=ttl_days),
                votes={},
            )
            self._by_id[short_id] = snap
            return snap

    def get_public(
        self,
        short_id: str,
        *,
        increment_views: bool = True,
        now: datetime | None = None,
    ) -> SharedTripSnapshot | None:
        clean = (short_id or '').strip().lower()
        if not SHORT_ID_RE.fullmatch(clean):
            return None
        current = _utc_now() if now is None else now
        with self._lock:
            snap = self._by_id.get(clean)
            if snap is None or not snap.is_accessible(current):
                return None
            assert_public_share_zero_pii(snap.payload, context='trip_share.serve')
            if increment_views:
                snap = replace(snap, view_count=snap.view_count + 1)
                self._by_id[clean] = snap
            return snap

    def record_vote(
        self,
        *,
        short_id: str,
        day_index: int,
        stop_index: int,
        reaction: VoteReaction,
        voter_fingerprint: str,
        now: datetime | None = None,
    ) -> SharedTripSnapshot:
        if reaction not in ALLOWED_VOTE_REACTIONS:
            raise TripShareValidationError(f'invalid vote reaction: {reaction!r}')
        clean_id = (short_id or '').strip().lower()
        if not SHORT_ID_RE.fullmatch(clean_id):
            raise LookupError('shared trip not found')
        current = _utc_now() if now is None else now
        slot_key = f'd{day_index}_s{stop_index}'
        voter_hash = hashlib.sha256((voter_fingerprint or 'anon').encode('utf-8')).hexdigest()[:16]

        with self._lock:
            snap = self._by_id.get(clean_id)
            if snap is None or not snap.is_accessible(current):
                raise LookupError('shared trip not found')
            # Verify slot exists in sanitized snapshot.
            days = snap.payload.get('days', ())
            matched_day = next((d for d in days if d.get('day_index') == day_index), None)
            if matched_day is None:
                raise TripShareValidationError('day_index out of range')
            stops = matched_day.get('stops', ())
            if not any(s.get('stop_index') == stop_index for s in stops):
                raise TripShareValidationError('stop_index out of range')

            dedupe = (clean_id, slot_key, f'{voter_hash}:{reaction}')
            if not self._record_dedupe_locked(dedupe):
                return snap

            votes_copy: dict[str, dict[str, int]] = {k: dict(v) for k, v in snap.votes.items()}
            bucket = votes_copy.setdefault(slot_key, {'upvote': 0, 'swap': 0})
            bucket[reaction] = bucket.get(reaction, 0) + 1
            updated = replace(snap, votes=votes_copy)
            self._by_id[clean_id] = updated
            return updated

    def revoke(
        self,
        *,
        short_id: str,
        caller_user_id: str,
        now: datetime | None = None,
    ) -> bool:
        clean_id = (short_id or '').strip().lower()
        current = _utc_now() if now is None else now
        with self._lock:
            snap = self._by_id.get(clean_id)
            if snap is None or snap.owner_user_id != (caller_user_id or '').strip():
                return False
            if snap.revoked_at is None:
                self._by_id[clean_id] = replace(snap, revoked_at=current)
            return True
