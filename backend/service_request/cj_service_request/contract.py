"""SERVICE-REQUEST@1 grammar, extensible service-type registry, and transitions (contracts/service-request/V1.md).

No storage, no I/O. W9-2 (#1769) builds the repository on these definitions.
Build 111-B generalizes the single-value `'gz_business_escort_zh_en'` lock into an extensible
``SERVICE_TYPES`` registry (while keeping ``SERVICE_TYPE`` and all legacy state transitions 100%
backward compatible).
"""
from __future__ import annotations

import datetime
import json
import re
from types import MappingProxyType
from typing import Mapping
import unicodedata
from dataclasses import dataclass

# Legacy default constant preserved for 100% backward compatibility with existing callers/tests.
SERVICE_TYPE = 'gz_business_escort_zh_en'
MAX_BODY = 8192


@dataclass(frozen=True)
class ServiceTypeSpec:
    """Registered human-service offering under SERVICE-REQUEST@1 (ADR-0009 & ADR-0010 §5)."""

    code: str
    scene_pack: str
    default_language: str
    city_scope: str  # 'single_city' | 'multi_city' | 'national'
    supported_cities: tuple[str, ...]  # empty tuple => national (any GB/T 2260 city)
    allowed_time_windows: tuple[str, ...]
    title_en: str
    title_zh: str
    payment_mode: str = 'outside_app'
    adr_0010_no_signing_or_payment_proxy: bool = True


_STANDARD_WINDOWS: tuple[str, ...] = ('half_day_am', 'half_day_pm', 'full_day')

SERVICE_TYPES: Mapping[str, ServiceTypeSpec] = MappingProxyType({
    'gz_business_escort_zh_en': ServiceTypeSpec(
        code='gz_business_escort_zh_en',
        scene_pack='business',
        default_language='zh_en',
        city_scope='single_city',
        supported_cities=('guangzhou',),
        allowed_time_windows=_STANDARD_WINDOWS,
        title_en='Guangzhou Business Escort (ZH/EN)',
        title_zh='广州中英商务陪同',
    ),
    'canton_fair_escort': ServiceTypeSpec(
        code='canton_fair_escort',
        scene_pack='business',
        default_language='zh_en',
        city_scope='single_city',
        supported_cities=('guangzhou',),
        allowed_time_windows=_STANDARD_WINDOWS,
        title_en='Canton Fair Buyer Escort & Transport',
        title_zh='广交会采购商陪同翻译与包车',
    ),
    'sourcing_market_interpreter': ServiceTypeSpec(
        code='sourcing_market_interpreter',
        scene_pack='sourcing',
        default_language='zh_en',
        city_scope='multi_city',
        supported_cities=('guangzhou', 'shenzhen', 'foshan', 'yiwu'),
        allowed_time_windows=_STANDARD_WINDOWS,
        title_en='Wholesale Market Buyer Interpreter & Driver Escort',
        title_zh='批发市场买手翻译与包车陪同',
    ),
    'multi_city_business_escort': ServiceTypeSpec(
        code='multi_city_business_escort',
        scene_pack='business',
        default_language='zh_en',
        city_scope='national',
        supported_cities=(),
        allowed_time_windows=_STANDARD_WINDOWS,
        title_en='Multi-City Business Interpreter & Escort',
        title_zh='多城商旅双语陪同与包车',
    ),
})

ALLOWED_SERVICE_TYPES: frozenset[str] = frozenset(SERVICE_TYPES)


def get_service_type(code: str) -> ServiceTypeSpec | None:
    if not isinstance(code, str):
        return None
    return SERVICE_TYPES.get(code)


def is_valid_service_type(code: str) -> bool:
    return isinstance(code, str) and code in SERVICE_TYPES


STATES = ('draft', 'user_confirmed', 'submitted', 'accepted', 'quoted', 'arranged', 'in_progress',
          'completed', 'user_cancelled', 'unavailable', 'outcome_unknown')
TERMINAL = frozenset({'completed', 'user_cancelled', 'unavailable', 'outcome_unknown'})
TRANSITIONS = {
    'submitted': {'accepted', 'unavailable', 'user_cancelled'},
    'accepted': {'quoted', 'unavailable', 'user_cancelled'},
    'quoted': {'quoted', 'arranged', 'unavailable', 'user_cancelled'},
    'arranged': {'in_progress', 'unavailable', 'user_cancelled', 'outcome_unknown'},
    'in_progress': {'completed', 'outcome_unknown'},
    'outcome_unknown': {'completed', 'unavailable'},
}
EVIDENCE = {
    'user_confirmed': 'consent', 'submitted': 'receipt', 'accepted': 'staff_accept', 'quoted': 'quote',
    'arranged': 'arrangement', 'in_progress': 'arrival', 'completed': 'completion_summary',
    'user_cancelled': 'cancellation', 'unavailable': 'unavailable_reason', 'outcome_unknown': 'unknown_reason',
}
ACTORS = frozenset({'user', 'staff', 'system'})
SHAREABLE = ('customer_name', 'language', 'service_date', 'time_window', 'venue', 'meeting_purpose',
             'counterpart', 'contact_phone')

_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')
_VERSION = re.compile(r'[A-Za-z0-9._-]{1,32}')
_DATE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', re.ASCII)
_PHONE = re.compile(r'\+[1-9][0-9]{7,14}', re.ASCII)
_KEYS = {'client_request_id', 'service_type', 'service_date', 'time_window', 'venue', 'customer_name',
         'contact_phone', 'meeting_purpose', 'counterpart', 'note', 'consents'}
_CONSENTS = {'location_sensitive', 'share_with_escort', 'cross_border', 'text_version'}


class InvalidInput(ValueError):
    pass


class InvalidTransition(ValueError):
    pass


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise InvalidInput('duplicate key')
        out[k] = v
    return out


def _text(value, limit, *, nonblank=False):
    if not isinstance(value, str) or '\x00' in value or len(value) > limit:
        raise InvalidInput('text')
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise InvalidInput('lone surrogate')
    if nonblank and not ''.join(ch for ch in value if unicodedata.category(ch) not in ('Cf', 'Zs', 'Zl', 'Zp', 'Cc')).strip():
        raise InvalidInput('blank')
    return value


@dataclass(frozen=True)
class Submission:
    original: bytes
    fields: dict

    @property
    def client_request_id(self) -> str:
        return self.fields['client_request_id']

    @property
    def service_type(self) -> str:
        return self.fields['service_type']

    @property
    def service_type_spec(self) -> ServiceTypeSpec:
        return SERVICE_TYPES[self.fields['service_type']]

    def shared_with_escort(self) -> list[str]:
        f = self.fields
        out = ['customer_name', 'language', 'service_date', 'time_window', 'venue']
        if f['meeting_purpose']:
            out.append('meeting_purpose')
        if f['counterpart'] is not None:
            out.append('counterpart')
        out.append('contact_phone')
        return out


def parse_submission(original: bytes) -> Submission:
    if not isinstance(original, bytes) or len(original) > MAX_BODY:
        raise InvalidInput('size')
    try:
        value = json.loads(original.decode('utf-8'), object_pairs_hook=_no_dupes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidInput('json') from exc
    if not isinstance(value, dict) or set(value) != _KEYS:
        raise InvalidInput('keys')
    if not isinstance(value['client_request_id'], str) or not _ID.fullmatch(value['client_request_id']):
        raise InvalidInput('client_request_id')
    spec = get_service_type(value['service_type'])
    if spec is None:
        raise InvalidInput('service_type')
    if not isinstance(value['service_date'], str) or not _DATE.fullmatch(value['service_date']):
        raise InvalidInput('service_date')
    try:
        datetime.date.fromisoformat(value['service_date'])
    except ValueError as exc:
        raise InvalidInput('service_date') from exc
    if value['time_window'] not in spec.allowed_time_windows:
        raise InvalidInput('time_window')
    _text(value['venue'], 200, nonblank=True)
    _text(value['customer_name'], 40, nonblank=True)
    if not isinstance(value['contact_phone'], str) or not _PHONE.fullmatch(value['contact_phone']):
        raise InvalidInput('contact_phone')
    _text(value['meeting_purpose'], 300)
    _text(value['note'], 500)
    cp = value['counterpart']
    if cp is not None:
        if not isinstance(cp, dict) or set(cp) != {'company', 'name'}:
            raise InvalidInput('counterpart')
        _text(cp['company'], 80)
        _text(cp['name'], 40)
        if not cp['company'].strip() and not cp['name'].strip():
            raise InvalidInput('counterpart empty')
    consents = value['consents']
    if not isinstance(consents, dict) or set(consents) != _CONSENTS:
        raise InvalidInput('consents')
    for key in ('location_sensitive', 'share_with_escort', 'cross_border'):
        if consents[key] is not True:
            raise InvalidInput('consent not given')
    if not isinstance(consents['text_version'], str) or not _VERSION.fullmatch(consents['text_version']):
        raise InvalidInput('text_version')
    return Submission(original, value)


def check_transition(current: str, target: str, actor: str, evidence_kind: str | None) -> None:
    if actor not in ACTORS:
        raise InvalidTransition('actor')
    if target not in TRANSITIONS.get(current, ()):
        raise InvalidTransition(f'{current} -> {target}')
    if target == 'user_cancelled' and actor == 'system':
        raise InvalidTransition('system cannot cancel for the user')
    if target == 'completed' and actor != 'staff':
        raise InvalidTransition('only staff may complete')
    if actor == 'user' and target != 'user_cancelled':
        raise InvalidTransition('user may only cancel')
    if evidence_kind != EVIDENCE[target]:
        raise InvalidInput('evidence_required')
