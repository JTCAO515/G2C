"""W2-1 decision helpers: five response postures and pure three-state hard-constraint evaluation.

Zero database, zero network, zero model calls, and no regex module (keeps the harness single-table rule in
`test_lio_harness.py`). When `CJ_LIO_HARNESS_DECISION` is `'0'` (default), `router.py`, `context.py`, and `turn.py`
stay byte-for-byte unchanged. When `'1'`, posture instructions enter section ⑦ `task_text` only — never section ①
`SYSTEM_PROMPT` or section ② `TOOLS`, so `prefix_key()` stays invariant.
"""
from dataclasses import dataclass
from datetime import date

POSTURES = ('plan', 'decide', 'do', 'explain', 'troubleshoot')
CONSTRAINT_RESULTS = ('satisfied', 'unsatisfied', 'unknown')
DECISION_STATUSES = ('decided', 'needs_question', 'indeterminate', 'no_match')
CONSTRAINT_OPS = ('truthy', 'max', 'min', 'equals', 'covers_time')

POSTURE_NOTES = {
    'plan': (
        'Response posture: plan — outline a practical sequence with timing, dependencies, and a simple fallback.'
    ),
    'decide': (
        'Response posture: decide — lead with one primary choice, 1–2 concrete reasons, 1 main tradeoff, and one '
        'optional alternative with when to switch. If a missing or stale hard condition could flip the pick, ask '
        'that single question or fall back to asking locally.'
    ),
    'do': (
        'Response posture: do — focus directly on the requested action or card, and report only confirmed state.'
    ),
    'explain': (
        'Response posture: explain — give a direct, concise explanation grounded in the provided facts and note '
        'anything unconfirmed.'
    ),
    'troubleshoot': (
        'Response posture: troubleshoot — lead with the immediate next check or fix, state what is unverified, '
        'and point to official help when needed.'
    ),
}

_TROUBLESHOOT_ZH = (
    '绑不上', '登不上', '打不开', '用不了', '不能用', '支付失败', '付款失败',
    '刷不了', '连不上', '报错', '出错', '故障', '坏了', '卡住', '被拒', '冻结',
    '没收到', '丢了', '丢失',
)
_TROUBLESHOOT_EN = (
    'not working', "doesn't work", "won't work", 'stopped working', 'failed',
    'failure', 'error', 'stuck', 'declined', 'rejected', 'frozen', 'blocked',
    'broken', 'unable to', "can't link", 'cannot link', "can't log", 'cannot log',
    "can't pay", 'cannot pay', 'locked out', 'troubleshoot', 'went wrong',
    'fix this',
)
_DECIDE_ZH = (
    '哪个好', '哪家好', '选哪个', '选哪家', '推荐哪', '对比', '比较', '二选一',
    '哪一个', '还是选', '更合适', '更好住', '更推荐',
)
_DECIDE_EN = (
    'which is better', 'which one', 'should i choose', 'should i pick',
    'should i stay', 'compare', 'comparison', 'vs', 'vs.', 'pick between',
    'choose between', 'better option', 'which hotel', 'which restaurant',
)
_ASCII_TOKEN_CHARS = frozenset('abcdefghijklmnopqrstuvwxyz0123456789_')


def _contains_phrase(text_lower, phrase):
    """Substring match for CJK phrases; ASCII word-boundary match for Latin phrases."""
    if not phrase.isascii():
        return phrase in text_lower
    start = 0
    end_limit = len(text_lower)
    plen = len(phrase)
    while True:
        idx = text_lower.find(phrase, start)
        if idx == -1:
            return False
        before_ok = idx == 0 or text_lower[idx - 1] not in _ASCII_TOKEN_CHARS
        after_pos = idx + plen
        after_ok = after_pos >= end_limit or text_lower[after_pos] not in _ASCII_TOKEN_CHARS
        if before_ok and after_ok:
            return True
        start = idx + 1


def posture_note(posture):
    if posture not in POSTURE_NOTES:
        raise ValueError(f'unknown posture: {posture!r}')
    return POSTURE_NOTES[posture]


def classify_posture(request, route, gate):
    """Rule-first posture classifier for section ⑦ `task_text`.

    Priority: safety/troubleshoot > do (`trip_edit` / `make_show_card`) > plan (`trip_plan`) > decide > explain.
    """
    text = (getattr(request, 'text', '') or '').casefold()
    if getattr(gate, 'risk', None) is not None or getattr(gate, 'notice', ()):
        return 'troubleshoot'
    if any(term in text for term in _TROUBLESHOOT_ZH) or any(_contains_phrase(text, term) for term in _TROUBLESHOOT_EN):
        return 'troubleshoot'
    intent_key = route.intent.key
    entry = getattr(request, 'entry', None)
    if intent_key in ('trip_edit', 'make_show_card') or entry == 'make_show_card':
        return 'do'
    if intent_key == 'trip_plan':
        return 'plan'
    if any(term in text for term in _DECIDE_ZH) or any(_contains_phrase(text, term) for term in _DECIDE_EN):
        return 'decide'
    return 'explain'


def _parse_day(value):
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or len(value) != 10 or value[4] != '-' or value[7] != '-':
        return None
    digits = value[:4] + value[5:7] + value[8:]
    if not (digits.isascii() and digits.isdigit()):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _parse_minutes(text, *, allow_2400=False):
    if not isinstance(text, str) or len(text) != 5 or text[2] != ':':
        return None
    hh, mm = text[:2], text[3:]
    if not (hh.isascii() and hh.isdigit() and mm.isascii() and mm.isdigit()):
        return None
    hour, minute = int(hh), int(mm)
    if allow_2400 and hour == 24 and minute == 0:
        return 1440
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour * 60 + minute
    return None


def _parse_window(value):
    """Return `(start_min, end_min, always_open)` or `None` when malformed.

    - `'24h'` -> `(0, 1440, True)`
    - `'HH:MM'` -> `(0, end_min, False)` (available until `HH:MM`)
    - `'HH:MM-HH:MM'` -> `(start_min, end_min, full_day)`; overnight windows have `start_min > end_min`.
    """
    if not isinstance(value, str):
        return None
    raw = value.strip().casefold()
    if raw == '24h':
        return (0, 1440, True)
    if '-' in raw:
        parts = raw.split('-')
        if len(parts) != 2:
            return None
        start_min = _parse_minutes(parts[0].strip())
        end_min = _parse_minutes(parts[1].strip(), allow_2400=True)
        if start_min is None or end_min is None:
            return None
        if start_min == 0 and end_min == 1440:
            return (0, 1440, True)
        if start_min == end_min:
            return (0, 1440, True)
        return (start_min, end_min, False)
    end_min = _parse_minutes(raw, allow_2400=True)
    if end_min is None:
        return None
    return (0, end_min, end_min == 1440)


def _covers_minute(window, minute):
    start_min, end_min, always_open = window
    if always_open:
        return True
    if start_min < end_min:
        return start_min <= minute <= end_min
    return minute >= start_min or minute <= end_min


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float('inf'), float('-inf')):
        return None
    return float(value)


@dataclass(frozen=True)
class FactValue:
    """One structured candidate fact with explicit verification window."""
    value: object = None
    status: str = 'unknown'  # 'satisfied' | 'unsatisfied' | 'unknown'
    verified_on: date | str | None = None
    review_due_on: date | str | None = None
    reason_key: str | None = None

    def __post_init__(self):
        if self.status not in CONSTRAINT_RESULTS:
            raise ValueError(f'invalid FactValue status: {self.status!r}')


@dataclass(frozen=True)
class HardConstraint:
    """One hard condition evaluated strictly as `satisfied | unsatisfied | unknown`."""
    key: str
    op: str = 'truthy'  # 'truthy' | 'max' | 'min' | 'equals' | 'covers_time'
    target: object = None
    question_key: str | None = None

    def __post_init__(self):
        if not isinstance(self.key, str) or not self.key.strip():
            raise ValueError('constraint key must be non-empty')
        if self.op not in CONSTRAINT_OPS:
            raise ValueError(f'invalid constraint op: {self.op!r}')


@dataclass(frozen=True)
class Candidate:
    """One candidate option with structured facts and deterministic tie-break rank (lower wins)."""
    id: str
    facts: dict
    reason_keys: tuple
    tradeoff: str
    rank: int = 0
    alt_when: str | None = None


@dataclass(frozen=True)
class DecisionOutcome:
    """Result of pure three-state hard-constraint evaluation."""
    status: str  # 'decided' | 'needs_question' | 'indeterminate' | 'no_match'
    matrix: dict  # {candidate_id: {constraint_key: 'satisfied' | 'unsatisfied' | 'unknown'}}
    verified_status: str  # 'verified' | 'stale' | 'unknown'
    primary_id: str | None = None
    primary_reason_keys: tuple = ()
    tradeoff: str | None = None
    alt_id: str | None = None
    alt_when: str | None = None
    discriminating_question: str | None = None
    fallback: str | None = None  # 'ask' when status in ('indeterminate', 'no_match')
    stale_keys: tuple = ()

    def to_pick_choice(self):
        """Return a validated `PickChoiceCard` when decided, else `None` (never hard-picks indeterminate cases)."""
        if self.status != 'decided' or self.primary_id is None:
            return None
        from .cards import PickChoiceCard
        return PickChoiceCard(
            primary_id=self.primary_id,
            primary_reason_keys=self.primary_reason_keys,
            tradeoff=self.tradeoff or '',
            verified_status=self.verified_status,
            alt_id=self.alt_id,
            alt_when=self.alt_when if self.alt_id is not None else None,
        )


def _fact_freshness(fact, as_of_day):
    """Return `(fresh, stale)`. Missing/unverified/inverted/expired facts are never fresh."""
    if fact is None:
        return (False, False)
    verified = _parse_day(fact.verified_on)
    due = _parse_day(fact.review_due_on)
    if verified is None or due is None or due < verified:
        return (False, False)
    if due < as_of_day:
        return (False, True)
    return (True, False)


def evaluate_constraint(fact, constraint, *, as_of):
    """Evaluate one candidate fact against one hard constraint.

    Returns `(result, stale)` where `result` is strictly one of `('satisfied', 'unsatisfied', 'unknown')`.
    Missing facts, unverified facts, and expired facts (`review_due_on < as_of`) always yield `'unknown'`.
    """
    as_of_day = _parse_day(as_of)
    if as_of_day is None:
        raise ValueError(f'invalid as_of date: {as_of!r}')
    if fact is None:
        return ('unknown', False)
    fresh, stale = _fact_freshness(fact, as_of_day)
    if not fresh:
        return ('unknown', stale)

    op = constraint.op
    if op == 'truthy':
        if fact.status == 'unknown':
            return ('unknown', False)
        return (fact.status, False)

    if op == 'covers_time':
        window = _parse_window(fact.value)
        if window is None:
            return ('unknown', False)
        if constraint.target is None:
            return ('satisfied' if window[2] else 'unknown', False)
        target_min = _parse_minutes(constraint.target)
        if target_min is None:
            return ('unknown', False)
        return ('satisfied' if _covers_minute(window, target_min) else 'unsatisfied', False)

    if constraint.target is None or fact.value is None:
        return ('unknown', False)

    if op == 'max':
        val, target = _number(fact.value), _number(constraint.target)
        if val is None or target is None:
            return ('unknown', False)
        return ('satisfied' if val <= target else 'unsatisfied', False)

    if op == 'min':
        val, target = _number(fact.value), _number(constraint.target)
        if val is None or target is None:
            return ('unknown', False)
        return ('satisfied' if val >= target else 'unsatisfied', False)

    if op == 'equals':
        return ('satisfied' if fact.value == constraint.target else 'unsatisfied', False)

    return ('unknown', False)


def _format_minute(minute):
    bounded = minute % 1440
    return f'{bounded // 60:02d}:{bounded % 60:02d}'


def _probe_targets(candidates, constraint, as_of_day):
    """Build deterministic probe values to test whether a missing traveler target flips the winner."""
    op = constraint.op
    if op == 'covers_time':
        points = {0, 720, 1200, 1410}  # 00:00, 12:00, 20:00, 23:30
        for candidate in candidates:
            fact = candidate.facts.get(constraint.key)
            fresh, _ = _fact_freshness(fact, as_of_day)
            if not fresh:
                continue
            window = _parse_window(fact.value)
            if window is None or window[2]:
                continue
            start_min, end_min, _ = window
            for boundary in (start_min, end_min):
                points.update(((boundary - 1) % 1440, boundary % 1440, (boundary + 1) % 1440))
        return tuple(_format_minute(p) for p in sorted(points))
    if op in ('max', 'min'):
        vals = []
        for candidate in candidates:
            fact = candidate.facts.get(constraint.key)
            fresh, _ = _fact_freshness(fact, as_of_day)
            num = _number(fact.value) if fresh and fact is not None else None
            if num is not None:
                vals.append(num)
        if not vals:
            return ()
        distinct = sorted(set(vals))
        probes = [distinct[0] - 1.0, *distinct, distinct[-1] + 1.0]
        return tuple(probes)
    if op == 'equals':
        vals = []
        for candidate in candidates:
            fact = candidate.facts.get(constraint.key)
            fresh, _ = _fact_freshness(fact, as_of_day)
            if fresh and fact is not None and fact.value is not None and fact.value not in vals:
                vals.append(fact.value)
        return tuple(vals)
    return ()


def _rank_candidates(candidates, matrix, constraints):
    order = sorted(candidates, key=lambda c: (c.rank, c.id))
    satisfied = [c for c in order if all(matrix[c.id][hc.key] == 'satisfied' for hc in constraints)]
    return satisfied


def _would_flip(candidates, constraints, missing_constraint, as_of_day):
    """True when supplying different valid values for `missing_constraint.target` changes the winning candidate ID."""
    probes = _probe_targets(candidates, missing_constraint, as_of_day)
    if len(probes) < 2:
        return False
    winners = set()
    for probe in probes:
        probed_constraints = tuple(
            HardConstraint(hc.key, hc.op, probe, hc.question_key) if hc.key == missing_constraint.key else hc
            for hc in constraints
        )
        probed_matrix = {
            c.id: {hc.key: evaluate_constraint(c.facts.get(hc.key), hc, as_of=as_of_day)[0] for hc in probed_constraints}
            for c in candidates
        }
        satisfied = _rank_candidates(candidates, probed_matrix, probed_constraints)
        winners.add(satisfied[0].id if satisfied else None)
        if len(winners) > 1:
            return True
    return False


def evaluate_candidates(candidates, hard_constraints, *, as_of):
    """Pure three-state hard-constraint decision engine.

    - Any missing, unverified, or expired (`review_due_on < as_of`) fact is strictly `'unknown'`.
    - When a missing traveler input (`constraint.target is None` for value-comparing ops) would flip the winner,
      returns `status='needs_question'` with exactly one `discriminating_question` (never guesses).
    - When one or more candidates satisfy every hard constraint (and no missing input flips the pick), returns
      `status='decided'` aligned to `pick_choice` (1 primary, 1–2 reason keys, 1 tradeoff, optional satisfied alt).
    - When zero candidates satisfy every hard constraint and at least one remains `'unknown'`, returns
      `status='indeterminate'` with `fallback='ask'` and never emits `verified_status='verified'`.
    - When every candidate has at least one `'unsatisfied'` hard constraint and none are `'unknown'`, returns
      `status='no_match'` with `fallback='ask'`.
    """
    as_of_day = _parse_day(as_of)
    if as_of_day is None:
        raise ValueError(f'invalid as_of date: {as_of!r}')

    candidates = tuple(candidates)
    constraints = tuple(hard_constraints)
    if not candidates:
        return DecisionOutcome(status='indeterminate', matrix={}, verified_status='unknown', fallback='ask')

    matrix = {}
    stale_keys = []
    for candidate in candidates:
        row = {}
        for constraint in constraints:
            result, stale = evaluate_constraint(candidate.facts.get(constraint.key), constraint, as_of=as_of_day)
            row[constraint.key] = result
            if stale and constraint.key not in stale_keys:
                stale_keys.append(constraint.key)
        matrix[candidate.id] = row

    # Check whether any missing traveler target could flip the winner before settling on a pick or fallback.
    for constraint in constraints:
        if constraint.op in ('covers_time', 'max', 'min', 'equals') and constraint.target is None:
            if _would_flip(candidates, constraints, constraint, as_of_day):
                q_key = constraint.question_key or constraint.key
                return DecisionOutcome(
                    status='needs_question',
                    matrix=matrix,
                    verified_status='stale' if stale_keys else 'unknown',
                    discriminating_question=q_key,
                    fallback='ask',
                    stale_keys=tuple(stale_keys),
                )

    satisfied = _rank_candidates(candidates, matrix, constraints)
    if satisfied:
        primary = satisfied[0]
        alt = satisfied[1] if len(satisfied) > 1 and satisfied[1].id != primary.id else None
        reasons = tuple(dict.fromkeys(r for r in primary.reason_keys if isinstance(r, str) and r.strip()))[:2]
        return DecisionOutcome(
            status='decided',
            matrix=matrix,
            verified_status='verified',
            primary_id=primary.id,
            primary_reason_keys=reasons,
            tradeoff=primary.tradeoff,
            alt_id=alt.id if alt is not None else None,
            alt_when=alt.alt_when if alt is not None else None,
            stale_keys=tuple(stale_keys),
        )

    any_unknown = any(
        result == 'unknown'
        for row in matrix.values()
        for result in row.values()
    )
    if any_unknown:
        return DecisionOutcome(
            status='indeterminate',
            matrix=matrix,
            verified_status='stale' if stale_keys else 'unknown',
            fallback='ask',
            stale_keys=tuple(stale_keys),
        )

    return DecisionOutcome(
        status='no_match',
        matrix=matrix,
        verified_status='verified',
        fallback='ask',
        stale_keys=tuple(stale_keys),
    )
