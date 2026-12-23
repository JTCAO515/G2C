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
_SAFETY_ENTRY_TOKENS = ('allergy', 'halal', 'mobility', 'diet', 'wheelchair', 'medical', 'pregnant')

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
    for entry in getattr(traveler, 'entries', ()):
        if getattr(entry, 'safety', False):
            return True
        low_key = (getattr(entry, 'key', '') or '').casefold()
        if any(token in low_key for token in _SAFETY_ENTRY_TOKENS):
            return True
    return False


def streaming_policy(route, state=None, *, gate=None):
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
