"""Tiered streaming policy (Option B) and AG-UI style honest progress events (#3588 Milestone B).

Pure and regex-free (respecting the `lio_harness` single-table rule: only `intents.py` and `checks.py` import `re`).

Policies:
- `stream_text`: normal explanation / culture / non-high-risk chat turns may emit validated text and `block_ready`
  events immediately to reduce perceived latency.
- `verify_before_emit`: high-risk policy (`entry_policy` / `policy` contract), safety / allergy / halal / mobility
  constraint turns, `trip_draft_plan`, `trip_edit`, and memory write/status turns must pass verification before any
  text or block reaches the traveler.

Honest progress events (`StreamEvent`):
- `status`: traveler-facing lookup status from fixed bilingual labels (never internal reasoning, SQL, tokens, IDs, or
  coordinates).
- `block_ready`: emitted strictly for blocks that pass `blocks.check_block()`.
- `text_delta`: answer text delta.
- `done`: terminal marker carrying outcome, active policy, and conservative flag.
"""
from dataclasses import dataclass

from . import blocks as blocks_module
from .data import pick_localized
from .failure import HIGH_RISK_CONTRACTS

STREAM_TEXT = 'stream_text'
VERIFY_BEFORE_EMIT = 'verify_before_emit'
STREAMING_MODES = (STREAM_TEXT, VERIFY_BEFORE_EMIT)
EVENT_KINDS = ('status', 'block_ready', 'text_delta', 'done')

# Decoupled SLA metrics (cross-review Q2: never count status/loading frames as semantic TTFU).
SLA_METRICS = ('TTFS', 'TTFC', 'TTLC')

# Monotonic Risk Plane (R0 < R1 < R2 < R3): risk can only escalate, never downgrade by regex label.
RISK_R0 = 'R0'  # casual chat / discovery
RISK_R1 = 'R1'  # single-fact read-only (weather, city transport, currency)
RISK_R2 = 'R2'  # visa/entry, allergy/safety, payment, or high-risk fact card injected
RISK_R3 = 'R3'  # trip write/edit, erasure/memory mutation, visual/untrusted screen input, emergency
RISK_ORDER = {RISK_R0: 0, RISK_R1: 1, RISK_R2: 2, RISK_R3: 3}

HIGH_RISK_FACT_DOMAINS = frozenset(('entry', 'payment', 'emergency', 'safety', 'medical'))
R1_READ_ONLY_INTENTS = frozenset(('weather', 'city_transport', 'general', 'food'))
R2_INTENTS = frozenset(('entry_policy', 'payment', 'lost_passport', 'lost_documents'))
R3_INTENTS = frozenset(('trip_draft_plan', 'trip_edit', 'memory_command', 'memory_query', 'emergency', 'overstay', 'decline'))
# Locales that have passed deterministic safety/routing regression for no-think fast path.
NO_THINK_VERIFIED_LOCALES = frozenset(('zh', 'en'))

VERIFY_FIRST_INTENTS = frozenset((
    'entry_policy',
    'trip_draft_plan',
    'trip_edit',
    'memory_command',
    'memory_query',
    'emergency',
    'overstay',
    'lost_passport',
    'lost_documents',
))
_SAFETY_ENTRY_TOKENS = (
    'allergy', 'allergic', 'allerg', 'halal', 'kosher', 'mobility', 'diet', 'wheelchair', 'medical', 'pregnant',
    'asthma', 'diabet', 'epipen', 'anaphyla', 'gluten', 'celiac', 'lactose', 'peanut', 'shellfish',
    '过敏', '忌口', '清真', '素食', '吃素', '轮椅', '无障碍', '行动不便', '哮喘', '糖尿病', '怀孕', '孕妇', '医疗', '心脏病',
)
_HIGH_RISK_KEY_TOKEN_DOMAINS = {
    'visa': 'entry',
    'overstay': 'entry',
    'xwk': 'entry',
    'immigration': 'entry',
    'border': 'entry',
    'arrival': 'entry',
    'pay': 'payment',
    'tax': 'payment',
    'refund': 'payment',
    'currency': 'payment',
    'alipay': 'payment',
    'wechat': 'payment',
    '12367': 'emergency',
    'hotline': 'emergency',
    'ambulance': 'emergency',
    'police': 'emergency',
    'hospital': 'emergency',
}
_KNOWN_BENIGN_VISITOR_TOKENS = frozenset((
    'transport', 'metro', 'rail', 'ride', 'hailing', 'internet', 'sim', 'data', 'booking',
))

PROGRESS_MESSAGES = {
    'place_search': {'zh': '正在查找符合条件的地点…', 'en': 'Searching matching places…'},
    'place_detail': {'zh': '正在核对地点详情…', 'en': 'Checking place details…'},
    'place_route': {'zh': '正在计算路线与预计耗时…', 'en': 'Checking the route and travel time…'},
    'transit_route': {'zh': '正在查询地铁与公交路线…', 'en': 'Looking up metro and bus routes…'},
    'weather': {'zh': '正在查询天气预报…', 'en': 'Checking the weather forecast…'},
    'fact': {'zh': '正在核对官方政策信息…', 'en': 'Checking official policy details…'},
    'visitor_fact': {'zh': '正在核对旅客实用信息…', 'en': 'Checking reviewed visitor guidance…'},
    'convert_currency': {'zh': '正在查参考汇率…', 'en': 'Looking up the reference exchange rate…'},
    'lookup_fact': {'zh': '正在核对已审信息卡…', 'en': 'Checking reviewed fact cards…'},
    'edit_trip': {'zh': '正在生成行程变更草案…', 'en': 'Preparing a trip change draft…'},
    'default': {'zh': '正在核对相关资料…', 'en': 'Checking the details…'},
}
PROGRESS_MESSAGES_I18N = {
    'default': {
        'fr': 'Vérification des informations…',
        'ja': '関連情報を確認しています…',
        'ru': 'Проверяю подробности…',
        'es': 'Comprobando los detalles…',
        'ko': '관련 정보를 확인하는 중…',
        'de': 'Details werden geprüft…',
    },
}
_FORBIDDEN_STATUS_MARKERS = (
    'select ', 'insert ', 'update ', 'delete ', 'drop ', ' where ', ' from ',
    'bearer ', 'api_key', 'apikey', 'token=', 'secret', 'password',
    'provider_id', 'trip_id', 'account_id', 'owner_account_id', 'run_id', 'message_id',
    'binding_digest', 'source_sha256', 'reasoning', 'chain-of-thought', 'sql',
    'op-', 'pl_', 'http://', 'https://',
)
MAX_STATUS_CHARS = 120


@dataclass(frozen=True)
class StreamEvent:
    kind: str
    payload: dict

    def __post_init__(self):
        if self.kind not in EVENT_KINDS:
            raise ValueError(f'invalid stream event kind: {self.kind!r}')
        if not isinstance(self.payload, dict):
            raise ValueError('stream event payload must be a dict')


def _has_active_safety_constraint(state, gate):
    if gate is not None:
        if gate.risk is not None or gate.keys or gate.notice or gate.allergy:
            return True
    if state is None:
        return False
    profile = getattr(state, 'safety_profile', None)
    if profile is not None and (getattr(profile, 'keys', ()) or getattr(profile, 'unread_entries', ())):
        return True
    traveler = getattr(state, 'traveler', None)
    entries = getattr(traveler, 'entries', ())
    if entries:
        from ..lio_memory_preferences import sensitive
        for entry in entries:
            if getattr(entry, 'safety', False):
                return True
            low_key = (getattr(entry, 'key', '') or '').casefold()
            raw_text = getattr(entry, 'text', '') or ''
            low_text = raw_text.casefold()
            if any(token in low_key or token in low_text for token in _SAFETY_ENTRY_TOKENS):
                return True
            if raw_text and sensitive(raw_text):
                return True
    return False


def _max_risk(*levels):
    best = RISK_R0
    for level in levels:
        if level in RISK_ORDER and RISK_ORDER[level] > RISK_ORDER[best]:
            best = level
    return best


NO_THINK_SAFE_INTENTS = frozenset(('weather', 'city_transport'))


def _card_domain(card):
    """Resolve FactCard domain across normal F-1 cards and catalogue-degraded fallback blocks.

    Checks `kind`, `domain`, and all dot/hyphen/underscore/colon key segments against high-risk domains
    and semantic tokens; unrecognized `visitor.*` fallback cards fail closed to `'safety'` (`RISK_R2`).
    """
    kind = (getattr(card, 'kind', '') or '').casefold()
    if kind in HIGH_RISK_FACT_DOMAINS:
        return kind
    domain = (getattr(card, 'domain', '') or '').casefold()
    if domain in HIGH_RISK_FACT_DOMAINS:
        return domain
    key = (getattr(card, 'key', '') or '').casefold()
    tokens = tuple(part for part in key.replace('-', '.').replace('_', '.').replace(':', '.').split('.') if part)
    for token in tokens:
        if token in HIGH_RISK_FACT_DOMAINS:
            return token
    token_set = set(tokens)
    if 'passport' in token_set and 'loss' in token_set:
        return 'emergency'
    for token in tokens:
        mapped = _HIGH_RISK_KEY_TOKEN_DOMAINS.get(token)
        if mapped is not None:
            return mapped
    if kind == 'visitor' and key.startswith('visitor.'):
        if not token_set.intersection(_KNOWN_BENIGN_VISITOR_TOKENS):
            return 'safety'
    if '.' in key:
        return key.split('.', 1)[0]
    if '-' in key:
        return key.split('-', 1)[0]
    return domain or kind


def turn_risk_level(route, state=None, *, gate=None, cards=(), visual_input=None):
    """Monotonic Risk Plane (R0..R3) decoupled from intent routing.

    Emission safety depends on injected fact domains, active safety profile, visual input, intent effort/risk,
    and write intents — never solely on regex route labels (Opus §2.3 / GPT §2.2 + P1-2 fix).
    """
    level = RISK_R0
    intent = getattr(route, 'intent', None)
    if intent is None:
        return RISK_R3
    if intent.key in R3_INTENTS or intent.channel in ('fixed', 'fixed_only'):
        level = _max_risk(level, RISK_R3)
    elif (
        intent.key in R2_INTENTS
        or intent.contract in HIGH_RISK_CONTRACTS
        or getattr(intent, 'risk', None) == 'high'
        or getattr(intent, 'effort', 'low') != 'low'
    ):
        level = _max_risk(level, RISK_R2)
    elif intent.key in R1_READ_ONLY_INTENTS:
        level = _max_risk(level, RISK_R1)
    elif intent.key not in ('about_lio', 'general'):
        # Unknown/unclassified intent fails closed to R2 rather than silently R0.
        level = _max_risk(level, RISK_R2)
    if gate is not None:
        if gate.risk is not None:
            level = _max_risk(level, RISK_R3)
        elif gate.keys or gate.notice or gate.allergy:
            level = _max_risk(level, RISK_R2)
    if _has_active_safety_constraint(state, gate):
        level = _max_risk(level, RISK_R2)
    if state is not None and getattr(state, 'writes', ()):
        level = _max_risk(level, RISK_R3)
    if visual_input is not None:
        level = _max_risk(level, RISK_R3)
    for card in cards or ():
        if _card_domain(card) in HIGH_RISK_FACT_DOMAINS:
            level = _max_risk(level, RISK_R2)
    return level


def no_think_admissible(route, state=None, *, gate=None, cards=(), visual_input=None, locale='en'):
    """Strict fail-closed allowlist for `thinking=disabled` (D = L ∧ I ∧ R ∧ S ∧ F ∧ V ∧ ¬H).

    Requires verified locale (zh/en), explicit low-risk single-turn read-only intent allowlist (`weather`,
    `city_transport`), low effort, no missing slots, no multi-turn history (`¬H`), no decision posture,
    and risk below R2.
    """
    norm_locale = (locale or '').split('-', 1)[0].casefold()
    if norm_locale not in NO_THINK_VERIFIED_LOCALES:
        return False
    intent = getattr(route, 'intent', None)
    if intent is None or intent.channel != 'model':
        return False
    if intent.key not in NO_THINK_SAFE_INTENTS:
        return False
    if getattr(intent, 'effort', 'low') != 'low' or getattr(intent, 'risk', None) == 'high':
        return False
    if getattr(route, 'missing', ()):
        return False
    if getattr(route, 'posture', None) == 'decide':
        return False
    if state is not None and getattr(state, 'history', ()):
        return False
    risk = turn_risk_level(route, state, gate=gate, cards=cards, visual_input=visual_input)
    if RISK_ORDER[risk] >= RISK_ORDER[RISK_R2]:
        return False
    if state is not None and getattr(state, 'active_decision', None) is not None:
        return False
    return True


def streaming_policy(route, state=None, *, gate=None, cards=(), visual_input=None):
    """Decide Option B streaming mode for a turn (`stream_text` vs `verify_before_emit`)."""
    intent = getattr(route, 'intent', None)
    if intent is None:
        return VERIFY_BEFORE_EMIT
    if intent.key in VERIFY_FIRST_INTENTS:
        return VERIFY_BEFORE_EMIT
    if intent.contract in HIGH_RISK_CONTRACTS or intent.channel in ('fixed', 'fixed_only'):
        return VERIFY_BEFORE_EMIT
    if _has_active_safety_constraint(state, gate):
        return VERIFY_BEFORE_EMIT
    if state is not None and getattr(state, 'writes', ()):
        return VERIFY_BEFORE_EMIT
    risk = turn_risk_level(route, state, gate=gate, cards=cards, visual_input=visual_input)
    if RISK_ORDER[risk] >= RISK_ORDER[RISK_R2]:
        return VERIFY_BEFORE_EMIT
    return STREAM_TEXT


def sanitize_status(text, *, fallback='Checking the details…'):
    """Ensure a status string is short, single-line, and leaks no SQL, tokens, reasoning, URLs, or internal IDs."""
    if not isinstance(text, str):
        return fallback
    clean = ' '.join(text.split()).strip()
    if not clean or len(clean) > MAX_STATUS_CHARS:
        return fallback
    lowered = clean.casefold()
    if any(marker in lowered for marker in _FORBIDDEN_STATUS_MARKERS):
        return fallback
    return clean


def status_event(tool_name, *, locale='en', stage='lookup'):
    """Build an honest traveler-facing `status` event for a tool lookup."""
    base = PROGRESS_MESSAGES.get(tool_name, PROGRESS_MESSAGES['default'])
    extra = PROGRESS_MESSAGES_I18N.get(tool_name, PROGRESS_MESSAGES_I18N['default'])
    text = sanitize_status(pick_localized(base, extra, locale))
    safe_tool = tool_name if tool_name in PROGRESS_MESSAGES else 'lookup'
    safe_stage = stage if stage in ('lookup', 'verify', 'compose') else 'lookup'
    return StreamEvent('status', {'tool': safe_tool, 'stage': safe_stage, 'text': text})


def block_ready_event(block, *, evidence_store=None):
    """Build a `block_ready` event only when `block` passes `blocks.check_block()`, else `None`."""
    if blocks_module.check_block(block, evidence_store=evidence_store) != ():
        return None
    return StreamEvent('block_ready', {'block': blocks_module.block_to_dict(block)})


def text_delta_event(text):
    return StreamEvent('text_delta', {'text': text})


def done_event(outcome, *, policy, conservative=False):
    safe_policy = policy if policy in STREAMING_MODES else VERIFY_BEFORE_EMIT
    return StreamEvent('done', {'outcome': outcome, 'policy': safe_policy, 'conservative': bool(conservative)})


def emit(ports, event):
    """Deliver a `StreamEvent` to optional `ports.emit_event` without altering turn execution when unset."""
    if event is None:
        return
    callback = getattr(ports, 'emit_event', None)
    if callback is None:
        return
    callback(event)
