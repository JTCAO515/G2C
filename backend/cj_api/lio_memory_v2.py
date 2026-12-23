"""Memory System 2.0 (#3589 Milestone C): four-dimensional orthogonal metadata and strict isolation policy.

Dimensions (orthogonal, never collapsed into one flag):
- `scope`: `turn_only` | `day_exception` | `journey` | `long_term`
- `subject`: `self` | `companion` | `gift_recipient`
- `provenance`: `user_confirmed` | `user_stated` | `inferred_pending`
- `temporal`: `TemporalValidity(valid_from, expires_at, superseded_by)`

Strict isolation red lines:
- Translation / relay requests (e.g. "帮我翻译我不吃牛肉") -> `turn_only`, never persisted to `self + long_term`.
- Companion preferences (e.g. "妻子不吃牛肉") -> `subject='companion'`, never persisted to `self + long_term`.
- Gift recipients (e.g. "给朋友买无糖茶") -> `subject='gift_recipient'`, never persisted to `self + long_term`.
- Single-day temporary states (e.g. "今天不想走") -> `scope='day_exception'` with `expires_at=today`, never `long_term`.
- Sensitive health / allergy / religion strings remain blocked by `lio_memory_preferences.sensitive()` so existing
  safety/allergy redlines stay intact.

Pure module: no database, no network, no model calls. Compatible with `MEMORY-RUN-CONSUME@3` via `to_prose_item()`.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import re
import unicodedata

from .lio_memory_preferences import normalize_sensitive_text, sensitive

MEMORY_V2_VERSION = 'memory.2'

SCOPES = ('turn_only', 'day_exception', 'journey', 'long_term')
SUBJECTS = ('self', 'companion', 'gift_recipient')
PROVENANCES = ('user_confirmed', 'user_stated', 'inferred_pending')
PROVENANCE_RANK = {
    'user_confirmed': 3,
    'user_stated': 2,
    'inferred_pending': 1,
}
_SCOPE_TO_EXTENT = {
    'long_term': 'long_term',
    'journey': 'trip',
    'day_exception': 'day_exception',
    'turn_only': None,
}
_PROVENANCE_TO_ORIGIN = {
    'user_confirmed': ('confirmed', True),
    'user_stated': ('stated', True),
    'inferred_pending': ('inferred', False),
}

_TRANSLATION_OR_RELAY = re.compile(
    r'(?:帮我|请帮我|麻烦|替我|帮她|帮他)?(?:翻译|翻成|译成|转述|转告|写给(?:服务员|店员|司机|前台)|念给|告诉(?:服务员|店员|司机))|'
    r'用(?:中文|英文|英语|日文|韩文|法文|西班牙文|俄文)(?:怎么)?(?:说|写)|'
    r'(?<![a-z])(?:translate(?:\s+(?:this|that|it|for\s+me))?|how\s+(?:do\s+i|to)\s+say|'
    r'say\s+(?:this|that|it)\s+in\s+(?:chinese|mandarin|english)|relay\s+this|tell\s+the\s+(?:waiter|staff|driver)|'
    r'write\s+a\s+note\s+for\s+the\s+(?:waiter|staff|driver))(?![a-z])',
    re.IGNORECASE,
)

# NOTE: These lexical guards are a conservative pure-module defense layer.
# When production write ports wire into Memory 2.0, pair them with structured extraction fields and allowlists
# rather than relying on regex matching alone.
_GIFT_RECIPIENT = re.compile(
    r'(?:给|买给|送给|送|带给)(?:我|我们)?(?:的)?(?:朋友|同事|客户|老板|领导|同学|邻居|亲戚|闺蜜|爸妈|父母|妈妈|爸爸|母亲|父亲|家人|长辈|爷爷|奶奶|外公|外婆|姐姐|哥哥|妹妹|弟弟|老师|别人|亲友)(?:们)?(?:买|挑|选|带|送|准备)?|'
    r'买.{0,12}(?:送人|送朋友|送同事|送家人|送长辈|送客户|送亲友|当礼物|做伴手礼)|'
    r'送人|送礼|伴手礼|手信|礼物|'
    r'(?<![a-z])(?:(?:gift|present|souvenir)\s+for|as\s+a\s+(?:gift|present|souvenir)|'
    r'buy(?:ing)?\s+.{0,40}\s+for\s+(?:a|an|my|our)\s+(?:friend|colleague|coworker|boss|client|mom|mother|dad|father|parents|sister|brother|teacher))(?![a-z])',
    re.IGNORECASE,
)

_COMPANION_SUBJECT = re.compile(
    r'(?:我|我们)?(?:的)?(?:妻子|老婆|太太|夫人|爱人|老公|丈夫|先生|伴侣|女友|男友|女朋友|男朋友|同行(?:人|者|伙伴)?|同伴|旅伴|朋友|闺蜜|同事|孩子|小孩|娃|儿子|女儿|父母|爸妈|妈妈|爸爸|母亲|父亲|长辈|老人|哥哥|姐姐|弟弟|妹妹|爷爷|奶奶|外公|外婆)(?:他|她)?(?:平时|通常|一般|今天|今晚|明天|这会|这次|这趟|也不|都|不|只|偏|更|比较|最|对|有|怕|容易|腿|脚|膝盖|走|吃|喝|喜欢|讨厌|爱|忌)|'
    r'(?:他|她)(?:平时|通常|一般|不吃|不能吃|不喝|不喜欢|喜欢|爱吃|怕辣|吃素|对.{1,8}过敏)|'
    r'(?<![a-z])(?:(?:my|our)\s+(?:wife|husband|spouse|partner|fianc[eé]e?|girlfriend|boyfriend|friend|companion|colleague|coworker|'
    r'son|daughter|kid|kids|child|children|mom|mum|mother|dad|father|parents|brother|sister|grandma|grandpa|grandparents)|'
    r'(?:wife|husband|spouse|partner|fianc[eé]e?|girlfriend|boyfriend|companion|son|daughter|kid|kids|child|children|mom|mum|mother|dad|father|parents|grandma|grandpa|grandparents)\s+'
    r'(?:likes?|loves?|prefers?|avoids?|hates?|dislikes?|wants?|needs?|can.?t|cannot|doesn.?t|don.?t|won.?t|is|are|has|have|was|eats?|drinks?|gets?|walks?|allergic)|'
    r'(?:travel(?:l?ing)?\s+)?companion\b|for\s+my\s+(?:wife|husband|partner|kid|kids|child|children|son|daughter|mom|dad|friend))(?![a-z])',
    re.IGNORECASE,
)

_DAY_EXCEPTION = re.compile(
    r'(?:今天|今日|今晚|今早|今午|今天下午|今天上午|今天晚上|明天|明日|明晚|明早|后天|这会|此刻|眼下|暂且|临时)(?:我|我们)?(?:只是|实在|有点|太|特别|不太|不想|不要|懒得|累|走不动|没力气|脚疼|腿疼|不舒服|只想|就想|想歇|休息|歇|跳过|不去|换个|少走|吃清淡|不吃辣|不逛|时间紧|赶时间)|'
    r'(?:我|我们)?(?:只是|就|今天|临时)?(?:想|打算|准备|决定)(?:今天|今日|今晚|明天|明日|明晚|后天)(?:歇|休息|躺|少走|不去|跳过|吃清淡|不吃辣|不逛|凑合|放慢|紧凑)|'
    r'就(?:今天|今晚|明天|后天|这一天)|只限(?:今天|今晚|明天|后天)|仅限(?:今天|今晚|明天|后天)|(?:今天|今晚|明天)而已|歇一天|'
    r'(?<![a-z])(?:(?:just|only)\s+(?:for\s+)?(?:today|tonight|tomorrow)|for\s+(?:today|tonight|tomorrow)\s+only|'
    r'(?:today|tonight|tomorrow)\s+i\s+(?:don.?t|do\s+not|can.?t|cannot|won.?t|feel\s+like|just\s+want|am\s+too\s+tired|am\s+tired)|'
    r'(?:don.?t|do\s+not|can.?t|cannot|won.?t)\s+(?:want|feel\s+like|wish)\b[^.!?;]{0,40}\b(?:today|tonight|tomorrow)|'
    r'(?:just|only)\s+want\s+to\s+(?:rest|relax|stay\s+in|chill|take\s+it\s+easy|skip)\b[^.!?;]{0,40}\b(?:today|tonight|tomorrow)|'
    r'(?:need|want)\s+a\s+(?:break|rest|day\s+off)\b[^.!?;]{0,40}\b(?:today|tonight|tomorrow)|'
    r'(?:too\s+tired|exhausted|worn\s+out|not\s+in\s+the\s+mood|skip\s+(?:walking|sightseeing|the\s+walk))\b[^.!?;]{0,40}\b(?:today|tonight|tomorrow)|'
    r'not\s+feeling\s+(?:well|up\s+for\s+walking)\s+(?:today|tonight|tomorrow))(?![a-z])',
    re.IGNORECASE,
)

_DAY_OFFSET_TOMORROW = re.compile(r'明天|明日|明晚|明早|\btomorrow\b', re.IGNORECASE)
_DAY_OFFSET_AFTER_TOMORROW = re.compile(r'后天', re.IGNORECASE)


def _coerce_date(value, label):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if type(value) is date:
        return value
    if type(value) is str:
        try:
            return date.fromisoformat(value)
        except ValueError as error:
            raise ValueError(f'{label} must be an ISO date') from error
    raise ValueError(f'{label} must be a date, datetime, ISO date string, or None')


def normalize_memory_text(text):
    """Canonical lowercase single-line text used for dedup and tombstone matching."""
    cleaned = ''.join(ch for ch in unicodedata.normalize('NFKC', str(text)) if unicodedata.category(ch) not in ('Cc', 'Cf'))
    return ' '.join(cleaned.casefold().split())


def _is_sensitive_text(text):
    if sensitive(text):
        return True
    raw_view, folded_view = normalize_sensitive_text(text)
    return sensitive(raw_view) or sensitive(folded_view)


@dataclass(frozen=True)
class TemporalValidity:
    """Temporal lifecycle metadata for Memory 2.0 records."""
    valid_from: date | None = None
    expires_at: date | None = None
    superseded_by: str | None = None

    def __post_init__(self):
        vf = _coerce_date(self.valid_from, 'valid_from')
        ea = _coerce_date(self.expires_at, 'expires_at')
        if vf is not None and ea is not None and ea < vf:
            raise ValueError('expires_at must not precede valid_from')
        if self.superseded_by is not None and (type(self.superseded_by) is not str or not self.superseded_by.strip()):
            raise ValueError('superseded_by must be a non-empty string or None')
        object.__setattr__(self, 'valid_from', vf)
        object.__setattr__(self, 'expires_at', ea)
        object.__setattr__(self, 'superseded_by', self.superseded_by.strip() if self.superseded_by else None)

    def is_expired(self, as_of: date) -> bool:
        day = _coerce_date(as_of, 'as_of')
        return self.expires_at is not None and day is not None and self.expires_at < day

    def is_active_on(self, as_of: date) -> bool:
        day = _coerce_date(as_of, 'as_of')
        if self.superseded_by is not None:
            return False
        if self.valid_from is not None and day is not None and self.valid_from > day:
            return False
        if self.expires_at is not None and day is not None and self.expires_at < day:
            return False
        return True


@dataclass(frozen=True)
class MemoryRecord:
    """One Memory 2.0 item with 4D orthogonal metadata and tombstone flag."""
    id: str
    source_id: str
    source_version: int
    slot: str
    text: str
    scope: str = 'long_term'
    subject: str = 'self'
    provenance: str = 'user_stated'
    temporal: TemporalValidity = TemporalValidity()
    user_locked: bool = False
    deleted: bool = False
    kind: str = 'preference'
    version: int = 1
    summary_key: str | None = None

    def __post_init__(self):
        for name in ('id', 'source_id', 'slot', 'text', 'kind'):
            val = getattr(self, name)
            if type(val) is not str or not val.strip():
                raise ValueError(f'{name} must be a non-empty string')
            object.__setattr__(self, name, val.strip())
        if type(self.source_version) is not int or self.source_version < 1:
            raise ValueError('source_version must be an int >= 1')
        if type(self.version) is not int or self.version < 1:
            raise ValueError('version must be an int >= 1')
        if self.scope not in SCOPES:
            raise ValueError(f'unsupported scope: {self.scope!r}')
        if self.subject not in SUBJECTS:
            raise ValueError(f'unsupported subject: {self.subject!r}')
        if self.provenance not in PROVENANCES:
            raise ValueError(f'unsupported provenance: {self.provenance!r}')
        if not isinstance(self.temporal, TemporalValidity):
            raise ValueError('temporal must be a TemporalValidity')
        if type(self.user_locked) is not bool or type(self.deleted) is not bool:
            raise ValueError('user_locked and deleted must be bool')
        if self.summary_key is not None:
            if type(self.summary_key) is not str or not self.summary_key.strip():
                raise ValueError('summary_key must be a non-empty string or None')
            object.__setattr__(self, 'summary_key', self.summary_key.strip())

    def is_tombstone(self) -> bool:
        return self.user_locked or self.deleted

    def is_active(self, as_of: date) -> bool:
        if self.is_tombstone():
            return False
        if self.scope == 'turn_only':
            return False
        if self.scope == 'day_exception' and self.temporal.expires_at is None:
            return False
        return self.temporal.is_active_on(as_of)

    def is_long_term_self(self) -> bool:
        return self.scope == 'long_term' and self.subject == 'self'

    def to_prose_item(self, *, recent: bool = False):
        """Convert to a `MEMORY-RUN-CONSUME@3` `MemoryItem`, or `None` when ineligible for prompt injection."""
        extent = _SCOPE_TO_EXTENT[self.scope]
        if extent is None or self.is_tombstone() or self.temporal.superseded_by is not None:
            return None
        origin, confirmed = _PROVENANCE_TO_ORIGIN[self.provenance]
        if self.scope == 'long_term' and self.subject != 'self':
            return None
        from .lio_memory_prose import MemoryItem
        return MemoryItem(
            source_id=self.source_id,
            source_version=self.source_version,
            slot=self.slot,
            text=self.text,
            extent=extent,
            origin=origin,
            confirmed=confirmed,
            active=True,
            recent=recent,
            expires_at=self.temporal.expires_at,
            kind=self.kind,
            subject=self.subject,
            version=self.version,
            provenance=self.provenance,
            valid_from=self.temporal.valid_from,
            superseded_by=self.temporal.superseded_by,
            user_locked=self.user_locked,
        )


@dataclass(frozen=True)
class WritePolicyDecision:
    """Result of classifying a candidate memory write against Memory 2.0 isolation rules."""
    allow_persist: bool
    allow_long_term_self: bool
    scope: str
    subject: str
    provenance: str
    expires_at: date | None
    reason: str


def classify_write_policy(
    text: str,
    *,
    scope: str = 'long_term',
    subject: str = 'self',
    provenance: str = 'user_stated',
    today: date | None = None,
    expires_at: date | None = None,
) -> WritePolicyDecision:
    """Classify an utterance/candidate and clamp `(scope, subject, expires_at)` to prevent profile pollution."""
    if scope not in SCOPES:
        raise ValueError(f'unsupported scope: {scope!r}')
    if subject not in SUBJECTS:
        raise ValueError(f'unsupported subject: {subject!r}')
    if provenance not in PROVENANCES:
        raise ValueError(f'unsupported provenance: {provenance!r}')
    ref_day = _coerce_date(today, 'today')
    exp = _coerce_date(expires_at, 'expires_at')
    raw = str(text or '').strip()
    if not raw:
        return WritePolicyDecision(False, False, 'turn_only', subject, provenance, ref_day, 'empty_text')

    # Rule 1: translation / relay requests are strictly turn_only and never persisted.
    if _TRANSLATION_OR_RELAY.search(raw):
        return WritePolicyDecision(False, False, 'turn_only', subject, provenance, ref_day, 'translation_or_relay')

    # Rule 2: gift recipient is never attributed to self + long_term.
    if _GIFT_RECIPIENT.search(raw) or subject == 'gift_recipient':
        clamped_scope = 'turn_only' if scope == 'turn_only' else 'journey'
        return WritePolicyDecision(
            clamped_scope != 'turn_only',
            False,
            clamped_scope,
            'gift_recipient',
            provenance,
            exp,
            'gift_recipient',
        )

    # Rule 3: companion preference is never attributed to self + long_term.
    if _COMPANION_SUBJECT.search(raw) or subject == 'companion':
        clamped_scope = 'turn_only' if scope == 'turn_only' else ('day_exception' if scope == 'day_exception' else 'journey')
        clamped_exp = exp if clamped_scope != 'day_exception' else (exp or ref_day)
        return WritePolicyDecision(
            clamped_scope != 'turn_only',
            False,
            clamped_scope,
            'companion',
            provenance,
            clamped_exp,
            'companion_subject',
        )

    # Rule 4: single-day temporary state becomes day_exception expiring on its target day (never long_term).
    if _DAY_EXCEPTION.search(raw) or scope == 'day_exception':
        day_offset = 2 if _DAY_OFFSET_AFTER_TOMORROW.search(raw) else (1 if _DAY_OFFSET_TOMORROW.search(raw) else 0)
        default_exp = (ref_day + timedelta(days=day_offset)) if ref_day is not None else None
        return WritePolicyDecision(
            ref_day is not None or exp is not None,
            False,
            'day_exception',
            subject,
            provenance,
            exp or default_exp,
            'day_exception',
        )

    # Rule 5: sensitive health/allergy/religion content never enters long_term self preference memory.
    if _is_sensitive_text(raw):
        return WritePolicyDecision(False, False, 'turn_only', subject, provenance, ref_day, 'sensitive_redline')

    # Rule 6: inferred_pending stays pending until explicitly confirmed.
    if provenance == 'inferred_pending':
        return WritePolicyDecision(True, False, scope, subject, provenance, exp, 'inferred_pending')

    if scope == 'turn_only':
        return WritePolicyDecision(False, False, 'turn_only', subject, provenance, exp, 'turn_only')

    allow_lt_self = scope == 'long_term' and subject == 'self'
    return WritePolicyDecision(True, allow_lt_self, scope, subject, provenance, exp, 'allowed')


def enforce_write_isolation(record: MemoryRecord, *, utterance: str = '', today: date | None = None) -> MemoryRecord:
    """Apply Memory 2.0 isolation rules to a proposed `MemoryRecord` before persistence or consolidation."""
    if record.is_tombstone():
        return record
    check_text = f'{utterance} {record.text}'.strip() if utterance else record.text
    ref_day = today if today is not None else record.temporal.valid_from
    decision = classify_write_policy(
        check_text,
        scope=record.scope,
        subject=record.subject,
        provenance=record.provenance,
        today=ref_day,
        expires_at=record.temporal.expires_at,
    )
    temporal = replace(record.temporal, expires_at=decision.expires_at) if decision.expires_at != record.temporal.expires_at else record.temporal
    return replace(record, scope=decision.scope, subject=decision.subject, temporal=temporal)


def can_persist_long_term_self(record: MemoryRecord, *, utterance: str = '') -> bool:
    """Hard gate: True only when a record is strictly eligible for `self + long_term` persistence."""
    if not isinstance(record, MemoryRecord) or record.is_tombstone() or record.temporal.superseded_by is not None:
        return False
    if record.subject != 'self' or record.scope != 'long_term' or record.provenance == 'inferred_pending':
        return False
    decision = classify_write_policy(
        f'{utterance} {record.text}'.strip() if utterance else record.text,
        scope=record.scope,
        subject=record.subject,
        provenance=record.provenance,
        today=record.temporal.valid_from,
        expires_at=record.temporal.expires_at,
    )
    return decision.allow_long_term_self
