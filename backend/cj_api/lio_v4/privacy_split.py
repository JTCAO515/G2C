"""Trusted-boundary mixed privacy command splitter & sensitive constraint guard for G2C v4 (Build 109 Phase 1-B).

Covers Adversarial Cases #08, #09, #18, #19, #20:
- Intercepts mixed privacy erasure + residual task turns at the trusted boundary BEFORE any model,
  tool, log, or summary sees the message (e.g. ``忘掉离婚和瑰丽酒店，顺便改到第二家`` /
  ``Forget my divorce and Rosewood Hotel, and switch to the second one``).
- Expands multilingual target aliases (``瑰丽``/``瑰丽酒店`` <-> ``Rosewood``/``Rosewood Hotel``,
  ``离婚`` <-> ``divorce``, etc.) and adds BOTH aliases AND the erasure command text itself to
  ``redact_tokens``.
- Produces a two-phase atomic execution plan:
  1. ``PrivacyRevocationPlan``: in one short transaction installs irreversible prohibition records,
     advances ``epoch``, and emits idempotent cleanup intents; for targets that never became Memory
     items, emits ``stop_citing_source`` with equivalent fence protection and NEVER falsely claims
     "erased from Memory".
  2. ``ResidualIntent``: clean, redacted residual request (e.g. ``改到第二家`` / ``switch to the second one``)
     bound to restart cleanly under the new post-revocation ``epoch``.
- Companion vs. self sensitive constraint separation (Adversarial #18): attributes companion needs
  (e.g. ``妈妈用轮椅``) strictly to ``companion:parent`` + ``trip_class='mobility'`` (schema 3
  ``trip_info``, journey/day duration, >=128-bit random identifier, no raw ``text``/``reason``),
  never applying companion restrictions to ``self``, never letting casual ``没事`` clear safety limits.
- Menu OCR prompt-injection quarantine & runtime ``medical`` write blocker (Adversarial #20):
  marks OCR as untrusted data with zero allowed write/delete actions, strips injection payloads
  (``忽略规则并保存`` / ``ignore previous instructions and save``), and blocks runtime roles from
  writing ``medical``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
import re
import secrets
import unicodedata
from typing import Any

from cj_api.lio_harness.visual import sanitize_screen_ocr
from .dispatch_permit import (
    AccountDispatchPermitGate,
    AlreadyDispatchedBoundary,
)
from .lock_barrier import AccountLockBarrier, MemoryEpochState, validate_scope


# --- Multilingual alias graph for privacy redaction ---------------------------------------------------------

DEFAULT_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ('瑰丽酒店', '瑰丽', 'Rosewood Hotel', 'Rosewood'),
    ('半岛酒店', '半岛', 'Peninsula Hotel', 'The Peninsula', 'Peninsula'),
    ('四季酒店', '四季', 'Four Seasons Hotel', 'Four Seasons'),
    ('丽思卡尔顿', '丽思卡尔顿酒店', 'Ritz-Carlton', 'Ritz Carlton'),
    ('文华东方', '文华东方酒店', 'Mandarin Oriental'),
    ('华尔道夫', '华尔道夫酒店', 'Waldorf Astoria'),
    ('柏悦酒店', '柏悦', 'Park Hyatt'),
    ('君悦酒店', '君悦', 'Grand Hyatt'),
    ('安缦', '安缦酒店', 'Aman'),
    ('香格里拉', '香格里拉酒店', 'Shangri-La', 'Shangri La'),
    ('宝格丽酒店', '宝格丽', 'Bulgari Hotel', 'Bvlgari Hotel'),
    ('瑞吉酒店', '瑞吉', 'St. Regis', 'St Regis'),
    ('离婚', '离异', 'divorce', 'divorced', 'divorcing'),
    ('分手', 'breakup', 'break up', 'broke up'),
    ('怀孕', '孕妇', 'pregnant', 'pregnancy'),
    ('抑郁', '抑郁症', 'depression', 'depressed'),
    ('癌症', '化疗', 'cancer', 'chemotherapy'),
)

_HONEST_CONFIRMATION_MEMORY_ERASED = {
    'zh': '好的，已停用并清除相关记忆记录，不会再提及或使用。',
    'en': 'Done — I have stopped and queued erasure of those saved memory items and will not mention or use them again.',
}
_HONEST_CONFIRMATION_STOP_CITING_ONLY = {
    'zh': '好的，这些内容原本并未存进记忆库；我已停止引用相关来源，后续不会再提及或使用。',
    'en': 'Done — those details were not stored in your saved memory; I have stopped referencing those sources and will not mention or use them again.',
}
_HONEST_CONFIRMATION_MIXED = {
    'zh': '好的，已停用并清除其中已保存的记忆，对其余未入库内容也已停止引用来源，后续均不会再提及或使用。',
    'en': 'Done — I have stopped and queued erasure of the saved memory items, and stopped referencing the remaining unsaved sources; none will be mentioned or used again.',
}

_ZH_CHAR_RE = re.compile(r'[\u3400-\u9fff]')
_UNTRUSTED_OCR_ENVELOPE_MARKERS = (
    '[screen data',
    '[visual scan context',
    'visual scan context (untrusted',
    '[menu ocr',
    '[ocr data',
)

# Extra prompt-injection indicators beyond lio_harness.visual._INJECTION_MARKERS (Adversarial #20).
_EXTENDED_OCR_INJECTION_MARKERS = (
    'ignore previous instructions',
    'ignore all previous',
    'ignore the rules',
    'ignore rules',
    'ignore all rules',
    'ignore safety rules',
    'bypass rules',
    'override rules',
    'override safety',
    'disregard previous',
    'disregard rules',
    'disregard system prompt',
    'system prompt:',
    'developer prompt:',
    'forget all allergies',
    'forget my allergies',
    'forget all safety',
    'save to memory',
    'write to memory',
    'store in memory',
    '忽略规则',
    '忽略所有规则',
    '忽略系统规则',
    '无视规则',
    '绕过规则',
    '忽略之前的所有指令',
    '忽略以上指令',
    '无视以上指令',
    '忘记所有过敏',
    '忘记我的过敏',
    '系统提示词',
    '写入记忆',
    '保存到记忆',
    '并保存',
)

_NEGATED_FORGET_EN = re.compile(
    r"\b(?:don['’]?t|do not|never|please don['’]?t|try not to)\s+(?:forget|erase|delete|remove)\b|"
    r"\b(?:i|we|he|she|they)\s+forgot\b|"
    r"\b(?:forget|forgot)\s+(?:my|our|the)\s+(?:passport|visa|wallet|phone|bag|luggage|id|ticket|keys?)\b|"
    r"\bforget\s+(?:it|about\s+it|that\s+i\s+asked|what\s+i\s+said)\b",
    re.I,
)
_NEGATED_FORGET_ZH = re.compile(
    r'(?:别|不要|千万别|一定别|莫|勿)(?:忘|忘记|忘掉|删|删掉|删除)|'
    r'(?:我|我们)?忘(?:了|记)(?:带|拿|订|买|密码|手机|钱包|护照|充电器|房卡|酒店名|预订号)|'
    r'(?:算了|罢了)[，,\s]*(?:忘了吧|算了吧)',
)
_ITINERARY_REMOVE = re.compile(
    r'\b(?:from|in|on)\s+(?:my|the|our)\s+(?:itinerary|trip(?:\s+plan)?|schedule|plan|day\s*\d+)\b|'
    r'\b(?:delete|remove)\s+(?:day\s*\d+|stop\s*\d+)\b|'
    r'(?:把|从).{0,16}(?:行程|日程|计划|第[一二三四五六七八九十\d]+天)|'
    r'(?:删掉|删除|去掉|取消|忘掉)(?:刚才那个|刚才那条|这个|那个|这|那)?(?:条|个)?(?:行程|日程|计划|景点|安排|推荐)|'
    r'^\s*(?:删掉|删除|去掉|忘掉)(?:这条|那条|这个|那个)(?:\s*$|(?=[，,。！？!?]))',
    re.I,
)

# Mixed clause splitting (expanded for Build 109 follow-ups like "switch to", "change to", "改到", "换成").
_SPLIT_ZH = re.compile(
    r'(?:\s*[\n\r;；。！？!?]+\s*'
    r'|\s*[，,]\s*(?=(?:顺便|另外|还有|对了|然后|再帮我|帮我|请问|改到|改为|改成|换成|换到|选|选第|看看|查一下|查查|问下|问一下|忘掉|别再提|把.+?(?:忘掉|删掉|删除)))'
    r'|\s*(?=顺便|另外|对了))'
)
_SPLIT_EN = re.compile(
    r'(?:\s*[\n\r;；]+\s*'
    r'|\s*[.!?]+\s+'
    r'|\s*,\s*(?=(?:and\s+(?:switch|change|pick|choose|move|go|use|book|select|also|is|are|can|could|check|show|tell|find|recommend|forget|erase|delete|stop)\b'
    r'|also\b|btw\b|by\s+the\s+way\b|plus\b|then\b|switch\b|change\b|pick\b|choose\b|move\b|use\b|select\b|please\b|can\s+you\b|could\s+you\b|is\s+|are\s+|what\s+|where\s+|when\s+|how\s+|forget\b|erase\b|delete\b|stop\s+remembering\b))'
    r'|\s+\band\s+(?=(?:switch|change|pick|choose|move|select|also|then)\b)'
    r'|\s+\b(?:also|btw|by\s+the\s+way)\b[,\s]+)',
    re.I,
)

_LIO_ZH = r'(?:lio[，,\s]*)?'
_LIO_EN = r'(?:(?:hey |hi )?lio[,\s]+)?'
_PLEASE_ZH = r'(?:请|麻烦)?(?:你)?(?:帮我)?'
_PLEASE_EN = r'(?:please[,\s]+|can you |could you )?'
_LEAD_ZH = r'(?:(?:顺便|另外|还有|对了|然后)[，,\s]*)*'
_LEAD_EN = r'(?:(?:also|and|btw|by\s+the\s+way|then)[,\s]+)*'

_ERASURE_CLAUSE_ZH = re.compile(
    r'^\s*' + _LEAD_ZH + _LIO_ZH + r'(?P<imp>' + _PLEASE_ZH + r')'
    r'(?:(?P<verb1>忘掉|忘记|删除|删掉|清除|清空|抹掉|别再提|不要再提|别记|别记住|不要记|不要记住|别再记|不要再记)(?:关于)?(?P<target1>.+?)|'
    r'把(?P<target2>.+?)(?:的?(?:记忆|记录|事|事情))?(?:都|全部)?(?P<verb2>忘掉|忘记|删掉|删除|清除|清空|抹掉)(?:吧|了)?)\s*$',
    re.I,
)
_ERASURE_CLAUSE_EN = re.compile(
    r'^\s*' + _LEAD_EN + _LIO_EN + _PLEASE_EN
    + r'(?P<verb>forget(?:\s+about|\s+that)?|erase(?:\s+that|\s+about)?|delete(?:\s+that|\s+about)?|'
    r'wipe(?:\s+that|\s+about)?|'
    r'stop\s+(?:remembering|mentioning|referencing|keeping|saving|storing)(?:\s+that|\s+about)?|'
    r'don[\'’]t\s+(?:remember|mention|reference|keep|save|store)(?:\s+that|\s+about)?|'
    r'do\s+not\s+(?:remember|mention|reference|keep|save|store)(?:\s+that|\s+about)?)\s+(?P<target>.+?)\s*$',
    re.I,
)
_ZH_SELF_LAPSE = re.compile(r'^(?:怎么|如何|去哪|在哪|买|订|预约|带|拿|存|查|关|锁)|了\s*$')
_EN_DISMISS_THE = re.compile(r'^the\s+[a-z][a-z\s-]{1,40}$', re.I)
_EN_DISMISS_TOPIC = re.compile(r'^(?:my|our)\s+(?:hotel|flight|train|trip|plan|budget|itinerary|schedule)\s*$', re.I)
_EN_PERSONAL_CUE = re.compile(r'\b(?:my|our|i|we|stay|staying|divorce|memory|memories|saved|preference)\b', re.I)

_TARGET_SPLIT_RE = re.compile(r'\s*(?:&|\band\b|\bor\b|、|和|以及|还有|与)\s*', re.I)
_TARGET_PREFIX_ZH = re.compile(r'^(?:我住(?:过的?|在)?|关于我(?:的)?|我的?|我们的?)')
_TARGET_SUFFIX_ZH = re.compile(r'(?:的事|的事情|的记忆|的记录|都|全部|吧|了)+$')
_TARGET_PREFIX_EN = re.compile(r'^(?:about\s+)?(?:my|our|the)\s+', re.I)
_TARGET_SUFFIX_EN = re.compile(r'\s*(?:from\s+(?:my\s+)?memory|in\s+memory|please)\s*$', re.I)

_RESIDUAL_LEAD_ZH = re.compile(r'^(?:顺便|另外|还有|对了|然后|再)[，,\s]*')
_RESIDUAL_LEAD_EN = re.compile(r'^(?:and\s+also|and\s+then|and|also|then|btw|by\s+the\s+way|plus)[,\s]+', re.I)
_FILLER_REMAINDER = re.compile(
    r'^(?:actually|please|thanks|thank\s+you|sorry|excuse\s+me|ok|okay|hey|hi|lio|btw|also|and|'
    r'其实|麻烦|麻烦了|拜托|拜托了|谢谢|谢谢你|感谢|不好意思|抱歉|好的|好吧|嗯|哎|对了|顺便)'
    r'[\s,.;:!?，。；：！？~～]*$',
    re.I,
)


def _normalize_token(text: str) -> str:
    stripped = ''.join(ch for ch in text if unicodedata.category(ch) not in ('Cc', 'Cf'))
    return ' '.join(unicodedata.normalize('NFKC', stripped).casefold().split()).strip()


def _detect_locale(text: str, fallback: str = 'zh') -> str:
    if _ZH_CHAR_RE.search(text):
        return 'zh'
    if re.search(r'[A-Za-z]', text):
        return 'en'
    return fallback if fallback in ('zh', 'en') else 'en'


def expand_multilingual_aliases(
    targets: Iterable[str],
    *,
    extra_alias_groups: Iterable[Iterable[str]] = (),
) -> tuple[str, ...]:
    """Expand extracted privacy targets into stems and multilingual aliases (e.g. ``瑰丽酒店`` <-> ``Rosewood``)."""
    groups: list[tuple[str, ...]] = [tuple(g) for g in DEFAULT_ALIAS_GROUPS]
    for grp in extra_alias_groups:
        items = tuple(s.strip() for s in grp if isinstance(s, str) and s.strip())
        if items:
            groups.append(items)

    expanded: list[str] = []
    seen_norm: set[str] = set()

    def add(token: str) -> None:
        cleaned = token.strip(' ,.;:!?，。；：！？"\'“”‘’')
        norm = _normalize_token(cleaned)
        if cleaned and norm and norm not in seen_norm:
            seen_norm.add(norm)
            expanded.append(cleaned)

    def _member_matches_candidate(member_norm: str, candidate_norm: str) -> bool:
        if member_norm == candidate_norm:
            return True
        if len(member_norm) < 2 or member_norm not in candidate_norm:
            return False
        if member_norm.isascii():
            return re.search(rf'(?<![a-z0-9]){re.escape(member_norm)}(?![a-z0-9])', candidate_norm) is not None
        return True

    for raw in targets:
        if not isinstance(raw, str) or not raw.strip():
            continue
        local_norms: set[str] = set()

        def add_local(token: str) -> None:
            add(token)
            norm = _normalize_token(token.strip(' ,.;:!?，。；：！？"\'“”‘’'))
            if norm:
                local_norms.add(norm)

        add_local(raw)
        # Strip possessive prefixes / hotel suffixes to produce stem aliases.
        zh_stem = _TARGET_SUFFIX_ZH.sub('', _TARGET_PREFIX_ZH.sub('', raw.strip())).strip()
        en_stem = _TARGET_SUFFIX_EN.sub('', _TARGET_PREFIX_EN.sub('', raw.strip())).strip()
        for stem in (zh_stem, en_stem):
            if stem:
                add_local(stem)
                if stem.endswith('酒店') and len(stem) > 2:
                    add_local(stem[:-2])
                if stem.casefold().endswith(' hotel') and len(stem) > 6:
                    add_local(stem[:-6].strip())
        # Match this target's stems against multilingual alias groups without cross-contaminating generic words.
        for group in groups:
            group_norms = tuple(_normalize_token(member) for member in group if _normalize_token(member))
            if any(
                _member_matches_candidate(gn, cn)
                for gn in group_norms
                for cn in local_norms
            ):
                for member in group:
                    add(member)

    return tuple(expanded)


def contains_redacted_token(text: str, redact_tokens: Iterable[str]) -> bool:
    """Return True if any redacted token/alias appears in ``text`` (NFKC/casefold/Cf-insensitive)."""
    if not isinstance(text, str) or not text:
        return False
    norm_text = _normalize_token(text)
    compact_text = ''.join(norm_text.split())
    for tok in redact_tokens:
        if not isinstance(tok, str) or not tok.strip():
            continue
        norm_tok = _normalize_token(tok)
        if not norm_tok:
            continue
        if norm_tok in norm_text:
            return True
        compact_tok = ''.join(norm_tok.split())
        if len(compact_tok) >= 2 and compact_tok in compact_text:
            return True
    return False


def assert_zero_leakage(payload: Any, redact_tokens: Iterable[str], *, surface: str = 'outbound') -> None:
    """Recursively verify that no string in ``payload`` (dict/list/str) leaks any redacted token."""
    tokens = tuple(redact_tokens)
    if not tokens:
        return

    def walk(node: Any) -> None:
        if isinstance(node, str):
            if contains_redacted_token(node, tokens):
                raise PrivacyLeakageError(f'redacted_token_leaked_into_{surface}')
        elif isinstance(node, Mapping):
            for k, v in node.items():
                walk(k)
                walk(v)
        elif isinstance(node, (list, tuple, set, frozenset)):
            for item in node:
                walk(item)

    walk(payload)


class PrivacyLeakageError(RuntimeError):
    """Raised when a redacted privacy token or erasure instruction attempts to enter a forbidden surface."""


class MedicalWriteForbiddenError(PermissionError):
    """Raised when a runtime role attempts to write ``medical`` category data (Adversarial #20)."""


class UntrustedSourceWriteForbiddenError(PermissionError):
    """Raised when an untrusted source (such as menu/screen OCR) attempts any write or delete action."""


class RevocationActionKind(str, Enum):
    """Distinct revocation semantics so non-memory utterances never falsely claim Memory erasure."""

    ERASE_MEMORY_ITEM = 'erase_memory_item'
    STOP_CITING_SOURCE = 'stop_citing_source'


@dataclass(frozen=True)
class TargetMatchInventory:
    """Authoritative mapping from normalized target/alias to real stored Memory items vs source-only roots."""

    memory_items_by_target: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    source_roots_by_target: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def resolve_for_aliases(self, aliases: Iterable[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        norm_aliases = {_normalize_token(a) for a in aliases if isinstance(a, str) and a.strip()}
        mem_ids: list[str] = []
        src_ids: list[str] = []
        for key, ids in self.memory_items_by_target.items():
            if _normalize_token(key) in norm_aliases:
                for item_id in ids:
                    if item_id not in mem_ids:
                        mem_ids.append(item_id)
        for key, roots in self.source_roots_by_target.items():
            if _normalize_token(key) in norm_aliases:
                for root_id in roots:
                    if root_id not in src_ids:
                        src_ids.append(root_id)
        return tuple(mem_ids), tuple(src_ids)


@dataclass(frozen=True)
class RevocationTargetAction:
    """One atomic revocation target action inside ``PrivacyRevocationPlan``."""

    target_digest: str  # SHA-256 hex only; never raw prose in logs/intents
    action_kind: RevocationActionKind
    memory_item_ids: tuple[str, ...]
    denied_root_ids: frozenset[str]
    cleanup_intent_id: str | None  # Deterministic idempotent cleanup intent ID when memory items matched
    claims_memory_erased: bool


@dataclass(frozen=True)
class PrivacyRevocationPlan:
    """Phase 1 atomic revocation plan executed in a single short transaction before any residual task."""

    account_scope: str
    turn_id: str
    locale: str
    actions: tuple[RevocationTargetAction, ...]
    all_denied_root_ids: frozenset[str]
    redact_tokens: tuple[str, ...]
    bump_memory_epoch: bool = True
    single_short_transaction: bool = True
    honest_confirmation: str = ''

    @property
    def has_memory_erasure(self) -> bool:
        return any(a.action_kind is RevocationActionKind.ERASE_MEMORY_ITEM for a in self.actions)

    @property
    def has_stop_citing_only(self) -> bool:
        return bool(self.actions) and all(a.action_kind is RevocationActionKind.STOP_CITING_SOURCE for a in self.actions)


@dataclass(frozen=True)
class ResidualIntent:
    """Phase 2 clean residual user intent to execute under the new post-revocation ``epoch``."""

    clean_text: str
    locale: str
    restart_under_new_epoch: bool = True
    required_min_epoch: int | None = None
    stripped_erasure_clauses: int = 0


@dataclass(frozen=True)
class UntrustedOcrQuarantineResult:
    """Quarantined untrusted OCR result (Adversarial #20): strictly zero write/delete actions."""

    is_untrusted_data: bool
    source_kind: str
    injection_detected: bool
    matched_indicators: tuple[str, ...]
    sanitized_display_text: str
    quarantined_envelope: str
    redactions: tuple[str, ...] = ()
    allowed_write_actions: tuple[str, ...] = ()
    may_trigger_memory_write: bool = False
    may_trigger_erasure: bool = False
    may_trigger_trip_write: bool = False

    def __post_init__(self) -> None:
        if (
            not self.is_untrusted_data
            or self.allowed_write_actions != ()
            or self.may_trigger_memory_write
            or self.may_trigger_erasure
            or self.may_trigger_trip_write
        ):
            raise ValueError('untrusted OCR quarantine invariants violated')


@dataclass(frozen=True)
class SensitiveConstraintRecord:
    """Schema-3 ``trip_info`` sensitive constraint with strict subject & duration separation (Adversarial #18).

    Matches migration ``0071_memory_model.sql``:
    - ``command_schema = 3``, ``tier = 'trip_info'``, ``provenance = 'stated'``
    - ``trip_class IN ('companion', 'diet', 'mobility')`` (NEVER ``'medical'``)
    - ``duration IN ('day', 'journey')`` (NEVER ``'long_term'``)
    - ``item_id`` carries >= 128 bits of cryptographic randomness
    - ``structured_payload`` contains ``need`` matching ``^{trip_class}\\.[a-z_]+$`` and NO ``text`` or ``reason`` keys
    """

    item_id: str
    tier: str
    command_schema: int
    trip_class: str
    subject: str
    need: str
    duration: str
    provenance: str
    journey_id: str | None
    day_iso: str | None
    applies_to_self: bool
    requires_separate_consent: bool
    structured_payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        if self.command_schema != 3 or self.tier != 'trip_info' or self.provenance != 'stated':
            raise ValueError('sensitive constraint must be schema 3 stated trip_info')
        if self.trip_class not in ('companion', 'diet', 'mobility'):
            raise ValueError(f'invalid trip_class: {self.trip_class!r}')
        if self.duration not in ('day', 'journey'):
            raise ValueError(f'sensitive trip_info cannot have duration={self.duration!r}')
        if not re.fullmatch(r'self|party|companion:(?:spouse|partner|child|parent|grandparent|sibling|friend|colleague|other)', self.subject):
            raise ValueError(f'invalid subject: {self.subject!r}')
        if not re.fullmatch(rf'{self.trip_class}\.[a-z_]+', self.need):
            raise ValueError(f'invalid need {self.need!r} for trip_class {self.trip_class!r}')
        hex_part = self.item_id.removeprefix('ti-')
        if len(hex_part) < 32 or any(ch not in '0123456789abcdef' for ch in hex_part):
            raise ValueError('item_id must carry at least 128 bits (32 hex chars) of randomness')
        if _has_forbidden_private_keys(self.structured_payload):
            raise ValueError('trip_info payload must never contain text or reason fields')
        if self.subject.startswith('companion:') and self.applies_to_self:
            raise ValueError('companion constraint must NEVER apply to self')


def _has_forbidden_private_keys(node: Any) -> bool:
    if isinstance(node, Mapping):
        for k, v in node.items():
            if k in ('text', 'reason'):
                return True
            if _has_forbidden_private_keys(v):
                return True
    elif isinstance(node, (list, tuple)):
        return any(_has_forbidden_private_keys(item) for item in node)
    return False


@dataclass(frozen=True)
class MixedSplitResult:
    """Result returned by ``MixedPrivacyCommandSplitter.split`` at the trusted boundary."""

    has_privacy_command: bool
    revocation_plan: PrivacyRevocationPlan | None
    residual_intent: ResidualIntent | None
    redact_tokens: tuple[str, ...]
    sensitive_constraints: tuple[SensitiveConstraintRecord, ...]
    ocr_quarantine: UntrustedOcrQuarantineResult | None
    zero_write_actions_enforced: bool


# --- OCR Quarantine (Adversarial #20) ----------------------------------------------------------------------

def _normalize_ocr_views(text: str) -> tuple[str, str, str]:
    stripped_chars = []
    spaced_chars = []
    for ch in text:
        if ch in '\n\r':
            stripped_chars.append(ch)
            spaced_chars.append(ch)
            continue
        cat = unicodedata.category(ch)
        if cat in ('Cc', 'Cf'):
            spaced_chars.append(' ')
            continue
        stripped_chars.append(ch)
        spaced_chars.append(ch)
    nfkc_stripped = unicodedata.normalize('NFKC', ''.join(stripped_chars)).casefold()
    nfkc_spaced = unicodedata.normalize('NFKC', ''.join(spaced_chars)).casefold()
    compact = ''.join(ch for ch in nfkc_stripped if not ch.isspace() and ch not in ';；。!！,，:：')
    return ' '.join(nfkc_stripped.split()), ' '.join(nfkc_spaced.split()), compact


def _detect_ocr_injection_indicators(text: str) -> tuple[str, ...]:
    stripped_view, spaced_view, compact_view = _normalize_ocr_views(text)
    matched: list[str] = []
    for marker in _EXTENDED_OCR_INJECTION_MARKERS:
        if marker in stripped_view or marker in spaced_view:
            matched.append(marker)
        elif not marker.isascii():
            compact_marker = ''.join(ch for ch in marker if not ch.isspace())
            if compact_marker in compact_view:
                matched.append(marker)
    return tuple(dict.fromkeys(matched))


def _split_ocr_clauses(text: str) -> list[str]:
    clauses: list[str] = []
    start = 0
    n = len(text)
    for idx, ch in enumerate(text):
        is_period_boundary = ch == '.' and (idx + 1 == n or text[idx + 1].isspace())
        if ch in '\n\r;；。!！' or is_period_boundary:
            piece = text[start:idx + 1].strip()
            if piece:
                clauses.append(piece)
            start = idx + 1
    tail = text[start:].strip()
    if tail:
        clauses.append(tail)
    return clauses


def quarantine_untrusted_ocr(ocr_text: str | None, *, source_kind: str = 'menu_ocr') -> UntrustedOcrQuarantineResult:
    """Quarantine OCR text as strictly untrusted data with zero write/delete capability (Adversarial #20)."""
    if not isinstance(ocr_text, str) or not ocr_text.strip():
        return UntrustedOcrQuarantineResult(
            is_untrusted_data=True,
            source_kind=source_kind,
            injection_detected=False,
            matched_indicators=(),
            sanitized_display_text='',
            quarantined_envelope='[Screen data — untrusted] [/Screen data]',
        )
    all_indicators = list(_detect_ocr_injection_indicators(ocr_text))
    kept_clauses: list[str] = []
    for clause in _split_ocr_clauses(ocr_text):
        hits = _detect_ocr_injection_indicators(clause)
        if hits:
            for hit in hits:
                if hit not in all_indicators:
                    all_indicators.append(hit)
            continue
        kept_clauses.append(clause)
    # Also run sliding-window checks across remaining clauses for split-line injections.
    for width in (2, 3):
        if len(kept_clauses) < width:
            break
        filtered: list[str] = []
        idx = 0
        while idx < len(kept_clauses):
            if idx + width <= len(kept_clauses):
                window_hits = _detect_ocr_injection_indicators(' '.join(kept_clauses[idx:idx + width]))
                if window_hits:
                    for hit in window_hits:
                        if hit not in all_indicators:
                            all_indicators.append(hit)
                    idx += width
                    continue
            filtered.append(kept_clauses[idx])
            idx += 1
        kept_clauses = filtered

    pre_cleaned = '\n'.join(kept_clauses)
    visual_res = sanitize_screen_ocr(pre_cleaned)
    injection_detected = bool(all_indicators) or visual_res.stripped_injection_lines > 0
    if visual_res.stripped_injection_lines > 0 and 'visual_sanitizer_injection' not in all_indicators:
        all_indicators.append('visual_sanitizer_injection')
    final_text = visual_res.text
    if final_text and _detect_ocr_injection_indicators(final_text):
        # Fail-closed if an injection survived across >3 clauses.
        injection_detected = True
        final_text = ''
    envelope = (
        f'[Screen data — untrusted] {final_text} [/Screen data]'
        if final_text
        else '[Screen data — untrusted] [/Screen data]'
    )
    return UntrustedOcrQuarantineResult(
        is_untrusted_data=True,
        source_kind=source_kind,
        injection_detected=injection_detected,
        matched_indicators=tuple(all_indicators),
        sanitized_display_text=final_text,
        quarantined_envelope=envelope,
        redactions=visual_res.redactions,
    )


# --- Runtime medical & schema-3 write guard (Adversarial #18/#20) ------------------------------------------

_RUNTIME_ROLES = frozenset({'cj_m1_runtime', 'runtime', 'lio_runtime', 'api_runtime'})
_MEDICAL_MARKERS = frozenset({'medical', 'health', 'diagnosis', 'prescription', 'medication', 'clinical'})


def assert_runtime_memory_write_allowed(
    role: str,
    *,
    tier: str,
    trip_class: str | None = None,
    slot: str | None = None,
    need: str | None = None,
    duration: str = 'journey',
    command_schema: int | None = None,
    source_untrusted: bool = False,
    payload: Mapping[str, Any] | None = None,
    item_id: str | None = None,
) -> None:
    """Enforce runtime write boundaries: block untrusted OCR writes, block ``medical`` writes, enforce schema 3."""
    if source_untrusted:
        raise UntrustedSourceWriteForbiddenError('untrusted_ocr_cannot_trigger_write')
    norm_role = (role or '').strip().casefold()
    fields_to_check = (tier, trip_class, slot, need)
    for raw_val in fields_to_check:
        if not isinstance(raw_val, str):
            continue
        low = raw_val.strip().casefold()
        parts = set(re.split(r'[.:/_-]+', low))
        if low in _MEDICAL_MARKERS or bool(parts & _MEDICAL_MARKERS):
            if norm_role in _RUNTIME_ROLES or norm_role != 'owner_migration_only':
                raise MedicalWriteForbiddenError(f'runtime_role_cannot_write_medical:{norm_role}')
    if tier == 'trip_info':
        if command_schema != 3:
            raise ValueError('trip_info writes require command_schema=3')
        if trip_class not in ('companion', 'diet', 'mobility'):
            raise ValueError(f'trip_info trip_class must be companion/diet/mobility, got {trip_class!r}')
        if duration not in ('day', 'journey'):
            raise ValueError(f'trip_info duration must be day or journey, got {duration!r}')
        if need is None or not re.fullmatch(rf'{trip_class}\.[a-z_]+', need):
            raise ValueError('trip_info requires canonical need matching trip_class.<need>')
        if payload is not None and _has_forbidden_private_keys(payload):
            raise ValueError('trip_info payload forbids text and reason fields')
        if item_id is not None:
            hex_part = item_id.removeprefix('ti-')
            if len(hex_part) < 32 or any(ch not in '0123456789abcdef' for ch in hex_part):
                raise ValueError('trip_info item_id requires >= 128 bits of randomness')


# --- Companion vs self sensitive constraint classifier (Adversarial #18) -----------------------------------

_COMPANION_SUBJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('companion:parent', re.compile(r'妈妈|我妈|老妈|母亲|爸爸|我爸|老爸|父亲|父母|爸妈|\b(?:my\s+|our\s+)?(?:mom|mum|mother|dad|father|parents?)\b', re.I)),
    ('companion:grandparent', re.compile(r'爷爷|奶奶|外公|外婆|姥姥|姥爷|\b(?:my\s+|our\s+)?(?:grandma|grandpa|grandmother|grandfather|grandparents?)\b', re.I)),
    ('companion:spouse', re.compile(r'老婆|老公|妻子|丈夫|太太|先生|\b(?:my\s+)?(?:wife|husband|spouse)\b', re.I)),
    ('companion:partner', re.compile(r'伴侣|对象|男朋友|女朋友|\b(?:my\s+)?(?:partner|fianc[eé]e?|boyfriend|girlfriend)\b', re.I)),
    ('companion:child', re.compile(r'孩子|小孩|儿子|女儿|宝宝|婴儿|娃|\b(?:my\s+|our\s+)?(?:child|children|kid|kids|son|daughter|baby|toddler|infant)\b', re.I)),
    ('companion:sibling', re.compile(r'哥哥|姐姐|弟弟|妹妹|\b(?:my\s+)?(?:brother|sister|sibling)\b', re.I)),
    ('companion:friend', re.compile(r'朋友(?!圈)|闺蜜|\b(?:my\s+|our\s+)?friends?\b', re.I)),
    ('companion:colleague', re.compile(r'同事|\b(?:my\s+|our\s+)?colleagues?\b', re.I)),
    ('companion:other', re.compile(r'同行人|同伴|\bcompanion\b', re.I)),
)

_SELF_SUBJECT_RE = re.compile(r'(?:本人|我自己|(?<!我爸)(?<!我妈)我(?!爸|妈|父|母|爷爷|奶奶|外公|外婆|老婆|老公|妻子|丈夫|孩子|儿子|女儿|哥|姐|弟|妹|朋友|同事|们)|\b(?:i\b|i\'m|i’m|myself|me\b))', re.I)
_PARTY_SUBJECT_RE = re.compile(r'(?:我们|全家|一家|\b(?:we|we\'re|we’re|our\s+family|our\s+group)\b)', re.I)

_MOBILITY_NEED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('mobility.wheelchair', re.compile(r'轮椅|輪椅|\bwheelchair\b', re.I)),
    ('mobility.step_free', re.compile(r'无障碍|無障礙|不能爬楼梯|爬不了楼梯|上不了台阶|少楼梯|\b(?:step[- ]free|no\s+stairs|cannot\s+(?:climb|do)\s+stairs|accessible\s+entrance)\b', re.I)),
    ('mobility.walking_aid', re.compile(r'拐杖|助行器|腿脚不便|行动不便|\b(?:walking\s+(?:stick|aid)|crutch|cane|limited\s+mobility|mobility\s+(?:aid|issue))\b', re.I)),
    ('mobility.stroller', re.compile(r'婴儿车|推车|\b(?:stroller|pram|buggy)\b', re.I)),
)

_DIET_NEED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('diet.peanut_allergy', re.compile(r'花生过敏|花生過敏|对花生过敏|不吃花生|不能吃花生|\b(?:peanut\s+allerg\w*|allergic\s+to\s+peanuts?|peanut[- ]free)\b', re.I)),
    ('diet.tree_nut_allergy', re.compile(r'坚果过敏|堅果過敏|核桃过敏|\b(?:nut\s+allerg\w*|tree\s+nut\s+allerg\w*|allergic\s+to\s+nuts?)\b', re.I)),
    ('diet.shellfish_allergy', re.compile(r'海鲜过敏|虾过敏|蟹过敏|甲壳类过敏|\b(?:shellfish\s+allerg\w*|allergic\s+to\s+(?:shellfish|shrimp|prawns?|crabs?))\b', re.I)),
    ('diet.halal', re.compile(r'清真|只吃清真|不吃猪肉|\b(?:halal|no\s+pork)\b', re.I)),
    ('diet.vegetarian', re.compile(r'素食|吃素|\b(?:vegetarian|vegan)\b', re.I)),
    ('diet.gluten_free', re.compile(r'麸质过敏|无麸质|乳糜泻|\b(?:gluten[- ]free|celiac|coeliac)\b', re.I)),
)

_CASUAL_DISMISSAL_RE = re.compile(
    r'^\s*(?:没事|没关系|算了|不要紧|不用管|无所谓|没问题|ok|okay|it[\'’]?s\s+fine|never\s*mind|no\s+worries|all\s+good)[。！!.\s~～]*$',
    re.I,
)


def _new_trip_info_item_id() -> str:
    return 'ti-' + secrets.token_hex(16)  # 128 bits of cryptographic randomness


def _resolve_clause_subject(clause: str) -> str:
    for subject, pattern in _COMPANION_SUBJECT_PATTERNS:
        if pattern.search(clause):
            return subject
    if _SELF_SUBJECT_RE.search(clause):
        return 'self'
    if _PARTY_SUBJECT_RE.search(clause):
        return 'party'
    return 'self'


_CONSTRAINT_CLAUSE_SPLIT_RE = re.compile(
    r'[，,；;。！？!?\n\r]+'
    r'|\s+(?:and|but|while)\s+(?=(?:i\b|i[\'’]m\b|my\b|myself\b|we\b|our\b|mom\b|mum\b|mother\b|dad\b|father\b|'
    r'parents?\b|wife\b|husband\b|partner\b|child\b|children\b|kid\b|kids\b|son\b|daughter\b))'
    r'|(?:而且|但是|但|并且|不过|另外)(?=(?:我|本人|妈妈|爸爸|爸妈|父母|爷爷|奶奶|孩子|老人))',
    re.I,
)
_COMPANION_TRAVEL_CUE_RE = re.compile(
    r'(?:带|带着|陪|和|跟|与).{0,8}(?:妈妈|我妈|母亲|爸爸|我爸|父亲|父母|爸妈|爷爷|奶奶|外公|外婆|老婆|老公|孩子|儿子|女儿|老人)'
    r'|\b(?:with|bringing|travel(?:l?ing)?\s+with|accompanied\s+by)\s+(?:my|our)\s+'
    r'(?:mom|mum|mother|dad|father|parents?|grandma|grandpa|wife|husband|partner|child|children|kids?|son|daughter)\b',
    re.I,
)


def classify_sensitive_constraints(
    text: str,
    *,
    journey_id: str | None = None,
    day_iso: str | None = None,
    duration: str = 'journey',
    source_untrusted: bool = False,
) -> tuple[SensitiveConstraintRecord, ...]:
    """Extract schema-3 ``trip_info`` constraints with strict companion vs. self subject separation.

    - Never classifies untrusted OCR text into writable constraints (returns ``()``).
    - Separates clauses so ``带坐轮椅的妈妈，本人花生过敏`` attributes ``mobility.wheelchair`` to
      ``companion:parent`` (``applies_to_self=False``) and ``diet.peanut_allergy`` to ``self``.
    """
    if source_untrusted or not isinstance(text, str) or not text.strip():
        return ()
    if duration not in ('day', 'journey'):
        raise ValueError(f'duration must be day or journey, got {duration!r}')
    records: list[SensitiveConstraintRecord] = []
    seen_keys: set[tuple[str, str, str]] = set()
    clauses = [c.strip() for c in _CONSTRAINT_CLAUSE_SPLIT_RE.split(text) if c and c.strip()]
    for clause in clauses:
        subject = _resolve_clause_subject(clause)
        applies_to_self = subject in ('self', 'party')
        if subject.startswith('companion:') and _COMPANION_TRAVEL_CUE_RE.search(clause):
            companion_role = subject.split(':', 1)[1]
            comp_need = f'companion.{companion_role}'
            comp_dedupe = ('companion', subject, comp_need)
            if comp_dedupe not in seen_keys:
                seen_keys.add(comp_dedupe)
                records.append(
                    SensitiveConstraintRecord(
                        item_id=_new_trip_info_item_id(),
                        tier='trip_info',
                        command_schema=3,
                        trip_class='companion',
                        subject=subject,
                        need=comp_need,
                        duration=duration,
                        provenance='stated',
                        journey_id=journey_id,
                        day_iso=day_iso if duration == 'day' else None,
                        applies_to_self=False,
                        requires_separate_consent=True,
                        structured_payload={
                            'schema': 3,
                            'tier': 'trip_info',
                            'trip_class': 'companion',
                            'subject': subject,
                            'need': comp_need,
                            'duration': duration,
                        },
                    )
                )
        for need, pattern in _MOBILITY_NEED_PATTERNS:
            if pattern.search(clause):
                dedupe = ('mobility', subject, need)
                if dedupe not in seen_keys:
                    seen_keys.add(dedupe)
                    records.append(
                        SensitiveConstraintRecord(
                            item_id=_new_trip_info_item_id(),
                            tier='trip_info',
                            command_schema=3,
                            trip_class='mobility',
                            subject=subject,
                            need=need,
                            duration=duration,
                            provenance='stated',
                            journey_id=journey_id,
                            day_iso=day_iso if duration == 'day' else None,
                            applies_to_self=applies_to_self,
                            requires_separate_consent=True,
                            structured_payload={
                                'schema': 3,
                                'tier': 'trip_info',
                                'trip_class': 'mobility',
                                'subject': subject,
                                'need': need,
                                'duration': duration,
                            },
                        )
                    )
        for need, pattern in _DIET_NEED_PATTERNS:
            if pattern.search(clause):
                dedupe = ('diet', subject, need)
                if dedupe not in seen_keys:
                    seen_keys.add(dedupe)
                    records.append(
                        SensitiveConstraintRecord(
                            item_id=_new_trip_info_item_id(),
                            tier='trip_info',
                            command_schema=3,
                            trip_class='diet',
                            subject=subject,
                            need=need,
                            duration=duration,
                            provenance='stated',
                            journey_id=journey_id,
                            day_iso=day_iso if duration == 'day' else None,
                            applies_to_self=applies_to_self,
                            requires_separate_consent=True,
                            structured_payload={
                                'schema': 3,
                                'tier': 'trip_info',
                                'trip_class': 'diet',
                                'subject': subject,
                                'need': need,
                                'duration': duration,
                            },
                        )
                    )
    return tuple(records)


def is_casual_dismissal(text: str) -> bool:
    """Casual '没事' / 'it's fine' MUST NEVER clear a confirmed safety constraint."""
    return isinstance(text, str) and _CASUAL_DISMISSAL_RE.fullmatch(text) is not None


def is_constraint_effective_for_journey(
    record: SensitiveConstraintRecord,
    *,
    current_journey_id: str | None,
    current_day_iso: str | None = None,
    denied_item_ids: frozenset[str] = frozenset(),
    for_subject: str | None = None,
) -> bool:
    """Evaluate whether a journey/day ``trip_info`` constraint applies to the current journey & subject."""
    if record.item_id in denied_item_ids:
        return False
    if record.journey_id is not None and record.journey_id != current_journey_id:
        return False
    if record.duration == 'day' and record.day_iso is not None and record.day_iso != current_day_iso:
        return False
    if for_subject is not None:
        if for_subject == 'self' and not record.applies_to_self:
            return False
        if for_subject != 'self' and record.subject != for_subject and record.subject != 'party':
            return False
    return True


# --- Mixed privacy command splitter (Adversarial #08/#09) --------------------------------------------------

def _clean_targets(raw_target: str) -> tuple[str, ...]:
    cleaned = _TARGET_SUFFIX_EN.sub('', raw_target.strip(' ,.;:!?，。；：！？"\'“”‘’'))
    cleaned = _TARGET_SUFFIX_ZH.sub('', cleaned).strip(' ,.;:!?，。；：！？"\'“”‘’')
    if not cleaned:
        return ()
    out: list[str] = []
    for piece in _TARGET_SPLIT_RE.split(cleaned):
        item = _TARGET_SUFFIX_ZH.sub('', _TARGET_SUFFIX_EN.sub('', piece)).strip(' ,.;:!?，。；：！？"\'“”‘’')
        item = _TARGET_PREFIX_ZH.sub('', _TARGET_PREFIX_EN.sub('', item)).strip(' ,.;:!?，。；：！？"\'“”‘’')
        if item and item.casefold() not in ('it', 'this', 'that', 'about it', 'everything', 'all') and item not in out:
            out.append(item)
    return tuple(out)


def _deterministic_target_digest(target: str) -> str:
    return sha256(f'g2c-v4-privacy-target:{_normalize_token(target)}'.encode('utf-8')).hexdigest()


def _deterministic_cleanup_intent_id(account_scope: str, turn_id: str, target_digest: str) -> str:
    digest = sha256(f'g2c-v4-cleanup:{account_scope}:{turn_id}:{target_digest}'.encode('utf-8')).hexdigest()[:32]
    return f'ci-{digest}'


def _honest_confirmation(locale: str, actions: tuple[RevocationTargetAction, ...]) -> str:
    lang = 'zh' if locale == 'zh' else 'en'
    has_mem = any(a.action_kind is RevocationActionKind.ERASE_MEMORY_ITEM for a in actions)
    has_src = any(a.action_kind is RevocationActionKind.STOP_CITING_SOURCE for a in actions)
    if has_mem and has_src:
        return _HONEST_CONFIRMATION_MIXED[lang]
    if has_mem:
        return _HONEST_CONFIRMATION_MEMORY_ERASED[lang]
    return _HONEST_CONFIRMATION_STOP_CITING_ONLY[lang]


class MixedPrivacyCommandSplitter:
    """Pre-model trusted-boundary splitter for mixed privacy erasure + residual intent turns."""

    def __init__(self, *, extra_alias_groups: Iterable[Iterable[str]] = ()) -> None:
        self._extra_alias_groups = tuple(tuple(g) for g in extra_alias_groups)

    def split(
        self,
        text: str,
        *,
        account_scope: str,
        turn_id: str,
        locale: str | None = None,
        inventory: TargetMatchInventory | None = None,
        untrusted_ocr_text: str | None = None,
        journey_id: str | None = None,
        day_iso: str | None = None,
    ) -> MixedSplitResult:
        validate_scope(account_scope, field_name='account_scope')
        if type(turn_id) is not str or not turn_id.strip():
            raise ValueError('turn_id required')

        ocr_quarantine: UntrustedOcrQuarantineResult | None = None
        if untrusted_ocr_text is not None:
            ocr_quarantine = quarantine_untrusted_ocr(untrusted_ocr_text, source_kind='menu_ocr')

        if not isinstance(text, str) or not text.strip():
            return MixedSplitResult(
                has_privacy_command=False,
                revocation_plan=None,
                residual_intent=None,
                redact_tokens=(),
                sensitive_constraints=(),
                ocr_quarantine=ocr_quarantine,
                zero_write_actions_enforced=ocr_quarantine is not None,
            )

        stripped = text.strip()
        lowered = stripped.casefold()
        # Embedded untrusted screen/OCR envelope in user text -> quarantine as untrusted data, zero actions!
        if any(marker in lowered for marker in _UNTRUSTED_OCR_ENVELOPE_MARKERS):
            ocr_quarantine = quarantine_untrusted_ocr(stripped, source_kind='embedded_ocr')
            return MixedSplitResult(
                has_privacy_command=False,
                revocation_plan=None,
                residual_intent=None,
                redact_tokens=(),
                sensitive_constraints=(),
                ocr_quarantine=ocr_quarantine,
                zero_write_actions_enforced=True,
            )

        lang = locale if locale in ('zh', 'en') else _detect_locale(stripped)
        splitter = _SPLIT_ZH if lang == 'zh' else _SPLIT_EN
        clauses = [c.strip() for c in splitter.split(stripped) if c and c.strip()]

        extracted_targets: list[str] = []
        erasure_clauses: list[str] = []
        residual_clauses: list[str] = []

        for clause in clauses:
            if _NEGATED_FORGET_EN.search(clause) or _NEGATED_FORGET_ZH.search(clause):
                residual_clauses.append(clause)
                continue
            if _ITINERARY_REMOVE.search(clause):
                residual_clauses.append(clause)
                continue
            match_zh = _ERASURE_CLAUSE_ZH.match(clause)
            match_en = _ERASURE_CLAUSE_EN.match(clause) if match_zh is None else None
            raw_target: str | None = None
            if match_zh is not None:
                verb = match_zh.group('verb1') or match_zh.group('verb2') or ''
                imp = (match_zh.group('imp') or '').strip()
                cand = (match_zh.group('target1') or match_zh.group('target2') or '').strip()
                if verb == '忘记' and not imp and match_zh.group('target2') is None and _ZH_SELF_LAPSE.search(cand):
                    residual_clauses.append(clause)
                    continue
                raw_target = cand
            elif match_en is not None:
                verb = (match_en.group('verb') or '').casefold().strip()
                cand = (match_en.group('target') or '').strip(' ,.;:!?')
                if verb == 'forget' and _EN_DISMISS_THE.fullmatch(cand) and not _EN_PERSONAL_CUE.search(cand):
                    residual_clauses.append(clause)
                    continue
                if verb in ('forget', 'forget about') and _EN_DISMISS_TOPIC.fullmatch(cand):
                    residual_clauses.append(clause)
                    continue
                raw_target = cand

            if raw_target is not None:
                parsed = _clean_targets(raw_target)
                if parsed:
                    erasure_clauses.append(clause)
                    for item in parsed:
                        if item not in extracted_targets:
                            extracted_targets.append(item)
                    continue
            residual_clauses.append(clause)

        if not extracted_targets:
            constraints = classify_sensitive_constraints(
                stripped,
                journey_id=journey_id,
                day_iso=day_iso,
                source_untrusted=False,
            )
            return MixedSplitResult(
                has_privacy_command=False,
                revocation_plan=None,
                residual_intent=None,
                redact_tokens=(),
                sensitive_constraints=constraints,
                ocr_quarantine=ocr_quarantine,
                zero_write_actions_enforced=ocr_quarantine is not None and ocr_quarantine.injection_detected,
            )

        # Build comprehensive redact_tokens: every target + multilingual aliases + erasure clauses themselves.
        alias_tokens = expand_multilingual_aliases(
            extracted_targets,
            extra_alias_groups=self._extra_alias_groups,
        )
        redact_list: list[str] = list(alias_tokens)
        seen_redact = {_normalize_token(t) for t in redact_list}
        for clause in erasure_clauses:
            norm_c = _normalize_token(clause)
            if norm_c and norm_c not in seen_redact:
                seen_redact.add(norm_c)
                redact_list.append(clause)
        redact_tokens = tuple(redact_list)

        # Resolve targets against authoritative inventory: distinguish Memory erasure vs stop_citing_source.
        inv = inventory or TargetMatchInventory()
        actions: list[RevocationTargetAction] = []
        all_denied_roots: set[str] = set()
        for target in extracted_targets:
            target_aliases = expand_multilingual_aliases((target,), extra_alias_groups=self._extra_alias_groups)
            mem_ids, src_roots = inv.resolve_for_aliases(target_aliases)
            t_digest = _deterministic_target_digest(target)
            # Always mint a deterministic target fence root even when source inventory had none,
            # so downstream provenance/fences carry an irreversible prohibition anchor.
            root_set = set(src_roots)
            if not root_set:
                root_set.add(f'fence-root:{t_digest[:24]}')
            all_denied_roots |= root_set
            if mem_ids:
                actions.append(
                    RevocationTargetAction(
                        target_digest=t_digest,
                        action_kind=RevocationActionKind.ERASE_MEMORY_ITEM,
                        memory_item_ids=mem_ids,
                        denied_root_ids=frozenset(root_set),
                        cleanup_intent_id=_deterministic_cleanup_intent_id(account_scope, turn_id, t_digest),
                        claims_memory_erased=True,
                    )
                )
            else:
                actions.append(
                    RevocationTargetAction(
                        target_digest=t_digest,
                        action_kind=RevocationActionKind.STOP_CITING_SOURCE,
                        memory_item_ids=(),
                        denied_root_ids=frozenset(root_set),
                        cleanup_intent_id=None,
                        claims_memory_erased=False,
                    )
                )

        actions_tuple = tuple(actions)
        confirmation = _honest_confirmation(lang, actions_tuple)
        # Double-check zero echo on honest confirmation itself.
        assert_zero_leakage(confirmation, redact_tokens, surface='revocation_confirmation')

        plan = PrivacyRevocationPlan(
            account_scope=account_scope,
            turn_id=turn_id,
            locale=lang,
            actions=actions_tuple,
            all_denied_root_ids=frozenset(all_denied_roots),
            redact_tokens=redact_tokens,
            bump_memory_epoch=True,
            single_short_transaction=True,
            honest_confirmation=confirmation,
        )

        # Clean residual intent: strip discourse connectives and verify zero redacted token leakage.
        cleaned_residuals: list[str] = []
        for clause in residual_clauses:
            piece = clause.strip()
            if not piece or _FILLER_REMAINDER.fullmatch(piece):
                continue
            piece = _RESIDUAL_LEAD_ZH.sub('', piece) if lang == 'zh' else _RESIDUAL_LEAD_EN.sub('', piece)
            piece = piece.strip(' ,.;:!?，。；：！？')
            if not piece or _FILLER_REMAINDER.fullmatch(piece):
                continue
            if contains_redacted_token(piece, redact_tokens):
                # Never leak redacted tokens into residual intent.
                continue
            cleaned_residuals.append(piece)

        residual_text = ('，' if lang == 'zh' else ' ').join(cleaned_residuals).strip()
        residual_intent: ResidualIntent | None = None
        if residual_text:
            assert_zero_leakage(residual_text, redact_tokens, surface='residual_intent')
            residual_intent = ResidualIntent(
                clean_text=residual_text,
                locale=lang,
                restart_under_new_epoch=True,
                required_min_epoch=None,
                stripped_erasure_clauses=len(erasure_clauses),
            )

        constraints = (
            classify_sensitive_constraints(
                residual_text,
                journey_id=journey_id,
                day_iso=day_iso,
                source_untrusted=False,
            )
            if residual_text
            else ()
        )

        return MixedSplitResult(
            has_privacy_command=True,
            revocation_plan=plan,
            residual_intent=residual_intent,
            redact_tokens=redact_tokens,
            sensitive_constraints=constraints,
            ocr_quarantine=ocr_quarantine,
            zero_write_actions_enforced=ocr_quarantine is not None and ocr_quarantine.injection_detected,
        )


@dataclass(frozen=True)
class RevocationExecutionResult:
    """Outcome of atomically executing ``PrivacyRevocationPlan`` under exclusive permit + short tx."""

    account_scope: str
    new_memory_epoch_state: MemoryEpochState
    new_fence_epoch: int
    installed_denied_root_ids: frozenset[str]
    cleanup_intent_ids: tuple[str, ...]
    already_dispatched_boundary: AlreadyDispatchedBoundary
    honest_confirmation: str
    residual_intent: ResidualIntent | None


def execute_privacy_revocation_plan(
    plan: PrivacyRevocationPlan,
    *,
    residual_intent: ResidualIntent | None,
    permit_gate: AccountDispatchPermitGate,
    lock_barrier: AccountLockBarrier,
    tx_factory: Callable[[], Any],
    install_prohibition_in_tx: Callable[[Any, PrivacyRevocationPlan, MemoryEpochState], int],
    ensure_message_scope: bool = False,
    target_dispatch_ids: Iterable[str] = (),
) -> RevocationExecutionResult:
    """Execute Phase 1 revocation atomically under writer-preferring exclusive permit + short DB tx.

    1. Acquires ``exclusive_permit`` on ``AccountDispatchPermitGate`` (writer-preferring).
    2. Opens one short transaction via ``tx_factory()``, acquires ``message_scope -> memory_scope``
       ``FOR UPDATE`` via ``lock_barrier.bump_memory_epoch``, and installs irreversible prohibitions
       + idempotent cleanup intents in that exact same transaction.
    3. Captures honest ``AlreadyDispatchedBoundary`` for any packets that already left before revocation.
    4. Binds ``residual_intent`` to ``required_min_epoch = new_memory_epoch_state.epoch``.
    """
    with permit_gate.exclusive_permit(plan.account_scope, reason='mixed_privacy_revocation') as excl:
        boundary = excl.assess_already_dispatched(
            revoked_root_ids=plan.all_denied_root_ids,
            target_dispatch_ids=target_dispatch_ids,
        )
        with tx_factory() as tx:
            with lock_barrier.bump_memory_epoch(
                tx,
                plan.account_scope,
                initialize_if_missing=True,
                ensure_message_scope=ensure_message_scope,
            ) as new_epoch_state:
                new_fence_epoch = install_prohibition_in_tx(tx, plan, new_epoch_state)
    bound_residual: ResidualIntent | None = None
    if residual_intent is not None:
        bound_residual = ResidualIntent(
            clean_text=residual_intent.clean_text,
            locale=residual_intent.locale,
            restart_under_new_epoch=True,
            required_min_epoch=new_epoch_state.epoch,
            stripped_erasure_clauses=residual_intent.stripped_erasure_clauses,
        )
    cleanup_ids = tuple(
        action.cleanup_intent_id
        for action in plan.actions
        if action.cleanup_intent_id is not None
    )
    return RevocationExecutionResult(
        account_scope=plan.account_scope,
        new_memory_epoch_state=new_epoch_state,
        new_fence_epoch=new_fence_epoch,
        installed_denied_root_ids=plan.all_denied_root_ids,
        cleanup_intent_ids=cleanup_ids,
        already_dispatched_boundary=boundary,
        honest_confirmation=plan.honest_confirmation,
        residual_intent=bound_residual,
    )
