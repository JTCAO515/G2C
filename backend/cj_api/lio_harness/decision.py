"""W2-1 decision helpers: five response postures and pure three-state hard-constraint evaluation.

Zero database, zero network, zero model calls, and no regex module (keeps the harness single-table rule in
`test_lio_harness.py`). When `CJ_LIO_HARNESS_DECISION` is `'0'` (default), `router.py`, `context.py`, and `turn.py`
stay byte-for-byte unchanged. When `'1'`, posture instructions enter section ⑦ `task_text` only — never section ①
`SYSTEM_PROMPT` or section ② `TOOLS`, so `prefix_key()` stays invariant.
"""
from dataclasses import dataclass
from datetime import date
import heapq
import json

POSTURES = ('plan', 'decide', 'do', 'explain', 'troubleshoot')
CONSTRAINT_RESULTS = ('satisfied', 'unsatisfied', 'unknown')
_RESULT_SEVERITY = {'satisfied': 0, 'unknown': 1, 'unsatisfied': 2}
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
_TROUBLESHOOT_I18N = (
    # German
    'funktioniert nicht', 'geht nicht', 'fehlgeschlagen', 'fehler', 'abgelehnt', 'gesperrt',
    'verloren', 'kann nicht bezahlen', 'kann mich nicht anmelden', 'problem beheben',
    # French
    'ne fonctionne pas', 'ne marche pas', 'échec', 'erreur', 'refusé', 'bloqué',
    'perdu', 'impossible de payer', 'impossible de me connecter', 'dépanner',
    # Spanish
    'no funciona', 'falló', 'error', 'rechazado', 'bloqueado', 'perdido',
    'no puedo pagar', 'no puedo iniciar sesión', 'solucionar',
    # Japanese
    '使えない', '開けない', 'ログインできない', '支払えない', 'エラー', '失敗', '拒否された', '紛失', '動かない',
    # Korean
    '안 돼요', '안돼요', '작동하지 않', '결제 실패', '로그인 안', '오류', '에러', '거절', '잃어버렸', '분실',
    # Russian
    'не работает', 'ошибка', 'отклонено', 'заблокировано', 'не проходит оплата',
    'не могу войти', 'не могу оплатить', 'потерял', 'потеряла', 'сломалось',
)
_DE_NEGATED_VERBS = ('funktioniert', 'klappt', 'geht')


def _has_de_negated_verb(text_lower):
    """Pure-string check for German verb-second negations ('funktioniert ... nicht') without regex."""
    for verb in _DE_NEGATED_VERBS:
        start = 0
        while True:
            idx = text_lower.find(verb, start)
            if idx == -1:
                break
            before_ok = idx == 0 or text_lower[idx - 1] not in _ASCII_TOKEN_CHARS
            after_pos = idx + len(verb)
            after_ok = after_pos >= len(text_lower) or text_lower[after_pos] not in _ASCII_TOKEN_CHARS
            if before_ok and after_ok:
                window = text_lower[after_pos:after_pos + 40]
                for sep in ('.', '?', '!'):
                    cut = window.find(sep)
                    if cut != -1:
                        window = window[:cut]
                if _contains_phrase(window, 'nicht'):
                    return True
            start = idx + 1
    return False


_DECIDE_ZH = (
    '哪个好', '哪家好', '选哪个', '选哪家', '推荐哪', '对比', '比较', '二选一',
    '哪一个', '还是选', '更合适', '更好住', '更推荐',
)
_DECIDE_EN = (
    'which is better', 'which one', 'should i choose', 'should i pick',
    'should i stay', 'compare', 'comparison', 'vs', 'vs.', 'pick between',
    'choose between', 'better option', 'which hotel', 'which restaurant',
)
_DECIDE_I18N = (
    # German
    'was ist besser', 'welche stadt', 'welches hotel', 'welches restaurant', 'welches viertel',
    'vergleichen', 'vergleich', 'entscheiden zwischen', 'bessere wahl', 'lohnt sich eher',
    # French
    'lequel est mieux', 'laquelle est mieux', 'comparer', 'comparaison', 'choisir entre',
    'quel hôtel', 'quelle ville', 'quel restaurant',
    # Spanish
    'cuál es mejor', 'cual es mejor', 'comparar', 'comparación', 'elegir entre',
    'qué hotel', 'qué ciudad', 'qué restaurante',
    # Japanese
    'どっちがいい', 'どちらがいい', '比較', 'どちらがおすすめ', 'どっちがおすすめ', 'どのホテル', 'どのエリア',
    # Korean
    '어디가 더 좋', '어느 쪽이', '비교', '어떤 호텔', '어느 도시', '둘 중',
    # Russian
    'что лучше', 'какой лучше', 'сравнить', 'сравнение', 'выбрать между', 'какой отель', 'какой город',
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

    Priority: safety/troubleshoot > do (`trip_edit` / `make_show_card`) > decide (`trip_compare_decide` or
    decision keywords) > plan (`trip_plan` / `trip_draft_plan`) > explain.
    """
    text = (getattr(request, 'text', '') or '').casefold()
    if getattr(gate, 'risk', None) is not None or getattr(gate, 'notice', ()):
        return 'troubleshoot'
    if (any(term in text for term in _TROUBLESHOOT_ZH)
            or any(_contains_phrase(text, term) for term in _TROUBLESHOOT_EN)
            or any(_contains_phrase(text, term) for term in _TROUBLESHOOT_I18N)
            or _has_de_negated_verb(text)):
        return 'troubleshoot'
    intent_key = route.intent.key
    entry = getattr(request, 'entry', None)
    if intent_key in ('trip_edit', 'make_show_card') or entry == 'make_show_card':
        return 'do'
    if intent_key == 'trip_compare_decide':
        return 'decide'
    if intent_key in ('trip_plan', 'trip_draft_plan'):
        return 'plan'
    if (any(term in text for term in _DECIDE_ZH)
            or any(_contains_phrase(text, term) for term in _DECIDE_EN)
            or any(_contains_phrase(text, term) for term in _DECIDE_I18N)):
        return 'decide'
    return 'explain'


def _parse_day(value):
    if type(value) is date:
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
    - `'HH:MM'` -> `(0, end_min, end_min == 1440)` (available until `HH:MM`; `'00:00'` matches `'00:00'` only)
    - `'HH:MM-HH:MM'` -> `(start_min, end_min, full_day)`; equal start/end (e.g. `'10:00-10:00'`) means 24h full day,
      and overnight windows have `start_min > end_min`.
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
    if start_min > end_min:
        return minute >= start_min or minute <= end_min
    return minute == start_min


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
    if fact.status == 'unknown':
        return ('unknown', False)
    if fact.status == 'unsatisfied':
        return ('unsatisfied', False)

    op = constraint.op
    if op == 'truthy':
        return ('satisfied', False)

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
        if isinstance(fact.value, bool) != isinstance(constraint.target, bool):
            return ('unsatisfied', False)
        return ('satisfied' if fact.value == constraint.target else 'unsatisfied', False)

    return ('unknown', False)


def _format_minute(minute):
    bounded = minute % 1440
    return f'{bounded // 60:02d}:{bounded % 60:02d}'


_UNSET = object()


def _probe_minutes(candidates, constraint, as_of_day):
    """Sorted distinct minute probe points in `[0, 1439]` for `covers_time`."""
    points = {0, 720, 1200, 1410}  # 00:00, 12:00, 20:00, 23:30
    for candidate in candidates:
        fact = candidate.facts.get(constraint.key)
        fresh, _ = _fact_freshness(fact, as_of_day)
        if not fresh or fact is None or fact.status != 'satisfied':
            continue
        window = _parse_window(fact.value)
        if window is None or window[2]:
            continue
        start_min, end_min, _ = window
        for boundary in (start_min, end_min):
            points.update(((boundary - 1) % 1440, boundary % 1440, (boundary + 1) % 1440))
    return tuple(sorted(points))


def _probe_targets(candidates, constraint, as_of_day):
    """Build deterministic probe values to test whether a missing traveler target flips the winner."""
    op = constraint.op
    if op == 'covers_time':
        return tuple(_format_minute(p) for p in _probe_minutes(candidates, constraint, as_of_day))
    if op in ('max', 'min'):
        vals = []
        for candidate in candidates:
            fact = candidate.facts.get(constraint.key)
            fresh, _ = _fact_freshness(fact, as_of_day)
            num = _number(fact.value) if fresh and fact is not None and fact.status == 'satisfied' else None
            if num is not None:
                vals.append(num)
        if not vals:
            return ()
        distinct = sorted(set(vals))
        return (distinct[0] - 1.0, *distinct, distinct[-1] + 1.0)
    if op == 'equals':
        seen_hashable = set()
        unhashable = []
        vals = []
        for candidate in candidates:
            fact = candidate.facts.get(constraint.key)
            fresh, _ = _fact_freshness(fact, as_of_day)
            if not (fresh and fact is not None and fact.status == 'satisfied' and fact.value is not None):
                continue
            val = fact.value
            dedup_key = (isinstance(val, bool), val)
            try:
                if dedup_key in seen_hashable:
                    continue
                seen_hashable.add(dedup_key)
            except TypeError:
                if val in unhashable:
                    continue
                unhashable.append(val)
            vals.append(val)
        return tuple(vals)
    return ()


def _rank_candidates(candidates, matrix, constraints):
    order = sorted(candidates, key=lambda c: (c.rank, c.id))
    satisfied = [c for c in order if all(matrix[c.id][hc.key] == 'satisfied' for hc in constraints)]
    return satisfied


def _distinct_winners_max_min(survivors, key, op, probes, as_of_day):
    items = []
    for rank_idx, candidate in enumerate(survivors):
        fact = candidate.facts.get(key)
        fresh, _ = _fact_freshness(fact, as_of_day)
        if not fresh or fact is None or fact.status != 'satisfied':
            continue
        num = _number(fact.value)
        if num is not None:
            items.append((num, rank_idx))
    if not items:
        return 0
    descending = op == 'min'
    items.sort(reverse=descending)
    probe_seq = reversed(probes) if descending else probes
    j = 0
    count = len(items)
    best = None
    winners = set()
    for probe in probe_seq:
        if descending:
            while j < count and items[j][0] >= probe:
                rank_idx = items[j][1]
                if best is None or rank_idx < best:
                    best = rank_idx
                j += 1
        else:
            while j < count and items[j][0] <= probe:
                rank_idx = items[j][1]
                if best is None or rank_idx < best:
                    best = rank_idx
                j += 1
        winners.add(survivors[best].id if best is not None else None)
    return len(winners)


def _would_flip_max_min(survivors, key, op, probes, as_of_day):
    return _distinct_winners_max_min(survivors, key, op, probes, as_of_day) > 1


def _distinct_winners_covers_time(survivors, key, probe_points, as_of_day):
    intervals = []
    for rank_idx, candidate in enumerate(survivors):
        fact = candidate.facts.get(key)
        fresh, _ = _fact_freshness(fact, as_of_day)
        if not fresh or fact is None or fact.status != 'satisfied':
            continue
        window = _parse_window(fact.value)
        if window is None:
            continue
        start_min, end_min, always_open = window
        if always_open:
            intervals.append((0, 1439, rank_idx))
        elif start_min < end_min:
            intervals.append((start_min, min(end_min, 1439), rank_idx))
        elif start_min > end_min:
            intervals.append((start_min, 1439, rank_idx))
            intervals.append((0, min(end_min, 1439), rank_idx))
        else:
            intervals.append((start_min, start_min, rank_idx))
    if not intervals:
        return 0
    intervals.sort()
    heap = []
    j = 0
    count = len(intervals)
    winners = set()
    for minute in probe_points:
        while j < count and intervals[j][0] <= minute:
            _, hi, rank_idx = intervals[j]
            heapq.heappush(heap, (rank_idx, hi))
            j += 1
        while heap and heap[0][1] < minute:
            heapq.heappop(heap)
        winners.add(survivors[heap[0][0]].id if heap else None)
    return len(winners)


def _would_flip_covers_time(survivors, key, probe_points, as_of_day):
    return _distinct_winners_covers_time(survivors, key, probe_points, as_of_day) > 1


def _distinct_winners_equals(survivors, key, probes, as_of_day):
    best_hashable = {}
    best_unhashable = []
    for candidate in survivors:
        fact = candidate.facts.get(key)
        fresh, _ = _fact_freshness(fact, as_of_day)
        if not (fresh and fact is not None and fact.status == 'satisfied' and fact.value is not None):
            continue
        val = fact.value
        dedup_key = (isinstance(val, bool), val)
        try:
            if dedup_key not in best_hashable:
                best_hashable[dedup_key] = candidate.id
        except TypeError:
            if not any(existing == val for existing, _ in best_unhashable):
                best_unhashable.append((val, candidate.id))
    matched_count = len(best_hashable) + len(best_unhashable)
    if matched_count == 0:
        return 0
    winners = set(best_hashable.values())
    winners.update(cid for _, cid in best_unhashable)
    if matched_count < len(probes):
        winners.add(None)
    return len(winners)


def _would_flip_equals(survivors, key, probes, as_of_day):
    return _distinct_winners_equals(survivors, key, probes, as_of_day) > 1


def _flip_outcome_count(candidates, constraints, missing_constraint, as_of_day, *, matrix=None, order=None, missing_idx=None):
    """Number of distinct winning outcomes (including None) induced by varying `missing_constraint.target`."""
    if order is None:
        order = sorted(candidates, key=lambda c: (c.rank, c.id))
    if missing_idx is None:
        missing_idx = next((i for i, hc in enumerate(constraints) if hc is missing_constraint), None)
        if missing_idx is None:
            missing_idx = next((i for i, hc in enumerate(constraints) if hc == missing_constraint), None)
    key = missing_constraint.key
    siblings = tuple(hc for i, hc in enumerate(constraints) if i != missing_idx)
    # Cross-key constraints whose traveler target is still missing must not asymmetrically eliminate candidates
    # when ranking which missing question has the highest information gain (same-key siblings remain strict).
    value_ops = ('covers_time', 'max', 'min', 'equals')
    if matrix is None:
        active_siblings = tuple(
            hc for hc in siblings
            if hc.key == key or not (hc.op in value_ops and hc.target is None)
        )
        survivors = [
            c for c in order
            if all(evaluate_constraint(c.facts.get(hc.key), hc, as_of=as_of_day)[0] == 'satisfied' for hc in active_siblings)
        ]
    else:
        other_keys = tuple(dict.fromkeys(
            hc.key for hc in siblings
            if hc.key != key and not (hc.op in value_ops and hc.target is None)
        ))
        same_key_siblings = tuple(hc for hc in siblings if hc.key == key)
        if same_key_siblings:
            survivors = [
                c for c in order
                if all(matrix[c.id][k] == 'satisfied' for k in other_keys)
                and all(evaluate_constraint(c.facts.get(key), hc, as_of=as_of_day)[0] == 'satisfied' for hc in same_key_siblings)
            ]
        else:
            survivors = [c for c in order if all(matrix[c.id][k] == 'satisfied' for k in other_keys)]
    if not survivors:
        return 0

    op = missing_constraint.op
    if op == 'covers_time':
        probe_points = _probe_minutes(candidates, missing_constraint, as_of_day)
        if len(probe_points) < 2:
            return 0
        return _distinct_winners_covers_time(survivors, key, probe_points, as_of_day)
    probes = _probe_targets(candidates, missing_constraint, as_of_day)
    if len(probes) < 2:
        return 0
    if op in ('max', 'min'):
        return _distinct_winners_max_min(survivors, key, op, probes, as_of_day)
    if op == 'equals':
        return _distinct_winners_equals(survivors, key, probes, as_of_day)
    return 0


def _would_flip(candidates, constraints, missing_constraint, as_of_day, *, matrix=None, order=None, missing_idx=None):
    """True when supplying different valid values for `missing_constraint.target` changes the winning candidate ID."""
    return _flip_outcome_count(
        candidates, constraints, missing_constraint, as_of_day,
        matrix=matrix, order=order, missing_idx=missing_idx,
    ) > 1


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
    if not candidates or not constraints:
        return DecisionOutcome(
            status='indeterminate',
            matrix={c.id: {} for c in candidates},
            verified_status='unknown',
            fallback='ask',
        )

    matrix = {}
    stale_keys = []
    for candidate in candidates:
        row = {}
        for constraint in constraints:
            result, stale = evaluate_constraint(candidate.facts.get(constraint.key), constraint, as_of=as_of_day)
            prev = row.get(constraint.key)
            if prev is None or _RESULT_SEVERITY[result] > _RESULT_SEVERITY[prev]:
                row[constraint.key] = result
            if stale and constraint.key not in stale_keys:
                stale_keys.append(constraint.key)
        matrix[candidate.id] = row

    order = sorted(candidates, key=lambda c: (c.rank, c.id))
    # Highest-information-gain single question: choose the missing traveler input that partitions the
    # winning candidates into the most distinct outcomes (deterministic tie-break by constraint order).
    best_gain, best_question = 1, None
    for idx, constraint in enumerate(constraints):
        if constraint.op in ('covers_time', 'max', 'min', 'equals') and constraint.target is None:
            gain = _flip_outcome_count(candidates, constraints, constraint, as_of_day, matrix=matrix, order=order, missing_idx=idx)
            if gain > best_gain:
                best_gain = gain
                best_question = constraint.question_key or constraint.key
    if best_question is not None:
        return DecisionOutcome(
            status='needs_question',
            matrix=matrix,
            verified_status='stale' if stale_keys else 'unknown',
            discriminating_question=best_question,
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


QUESTION_TEMPLATES = {
    'arrival_time': {
        'zh': '你预计几点到店或入住？',
        'en': 'What time do you expect to arrive or check in?',
        'fr': 'À quelle heure prévoyez-vous d’arriver ou de faire le check-in ?',
        'ja': '何時ごろ到着・チェックインの予定ですか？',
        'ru': 'Во сколько вы планируете прибыть или заселиться?',
        'es': '¿A qué hora esperas llegar o hacer el check-in?',
        'ko': '몇 시쯤 도착하거나 체크인하실 예정인가요?',
        'de': 'Um wie viel Uhr planen Sie anzukommen oder einzuchecken?',
    },
    'budget_cny': {
        'zh': '你这次的大致预算上限是多少（人民币或你常用的币种都可以）？',
        'en': 'What is your approximate budget ceiling (in your preferred currency or CNY)?',
        'fr': 'Quel est votre budget maximal approximatif (dans votre devise ou en CNY) ?',
        'ja': 'おおよその予算上限はどのくらいですか（普段お使いの通貨でも人民元でも構いません）？',
        'ru': 'Каков ваш примерный верхний предел бюджета (в удобной валюте или в юанях)?',
        'es': '¿Cuál es tu presupuesto máximo aproximado (en tu moneda habitual o en CNY)?',
        'ko': '대략적인 예산 상한은 얼마인가요(편한 통화나 위안화 모두 괜찮아요)?',
        'de': 'Wo liegt Ihre ungefähre Budgetobergrenze (in Ihrer Wunschwährung oder CNY)?',
    },
    'step_free_entry': {
        'zh': '这次是否需要全程无障碍通行？',
        'en': 'Do you need step-free access throughout?',
        'fr': 'Avez-vous besoin d’un accès entièrement sans marches ?',
        'ja': '全行程でバリアフリー（段差なし）が必要ですか？',
        'ru': 'Нужен ли безбарьерный доступ без ступеней на всём маршруте?',
        'es': '¿Necesitas acceso sin escalones durante todo el recorrido?',
        'ko': '전 구간에 계단 없는 무장애 이동이 필요하신가요?',
        'de': 'Benötigen Sie durchgehend barrierefreien Zugang ohne Stufen?',
    },
    'allergen_safe': {
        'zh': '有没有需要严格避开的过敏原？',
        'en': 'Are there specific allergens that must be avoided?',
        'fr': 'Y a-t-il des allergènes précis à éviter absolument ?',
        'ja': '厳密に避けるべきアレルゲンはありますか？',
        'ru': 'Есть ли конкретные аллергены, которых нужно строго избегать?',
        'es': '¿Hay alérgenos específicos que debas evitar estrictamente?',
        'ko': '반드시 피해야 할 특정 알레르기 유발 식품이 있나요?',
        'de': 'Gibt es bestimmte Allergene, die strikt vermieden werden müssen?',
    },
    'halal': {
        'zh': '是否必须是清真认证的餐厅？',
        'en': 'Does the restaurant need to be verified halal?',
        'fr': 'Le restaurant doit-il obligatoirement être certifié halal ?',
        'ja': 'ハラル認証済みのレストランである必要がありますか？',
        'ru': 'Ресторан обязательно должен быть сертифицирован как халяльный?',
        'es': '¿El restaurante tiene que ser obligatoriamente halal certificado?',
        'ko': '반드시 할랄 인증 식당이어야 하나요?',
        'de': 'Muss das Restaurant zwingend halal-zertifiziert sein?',
    },
}

_GENERIC_QUESTION_TEMPLATES = {
    'zh': '请先确认一下“{label}”的具体要求？',
    'en': 'Could you confirm your requirement for {label}?',
    'fr': 'Pouvez-vous confirmer votre exigence concernant « {label} » ?',
    'ja': '「{label}」についての具体的なご希望を教えていただけますか？',
    'ru': 'Уточните, пожалуйста, ваше требование по пункту «{label}»?',
    'es': '¿Puedes confirmar tu requisito sobre «{label}»?',
    'ko': '‘{label}’에 대한 구체적인 조건을 확인해 주실 수 있나요?',
    'de': 'Könnten Sie Ihre Anforderung für „{label}“ kurz bestätigen?',
}


def _resolve_8lang(locale):
    from ..i18n_locales import SUPPORTED_LOCALES, normalize_locale
    return normalize_locale(locale, enabled=SUPPORTED_LOCALES)


def discriminating_question_text(question_key, *, locale='zh'):
    """Return one crisp clarifying question for `question_key` in any of the 8 supported locales."""
    lang = _resolve_8lang(locale)
    template = QUESTION_TEMPLATES.get(question_key)
    if template is not None:
        return template.get(lang, template['en'])
    label = ' '.join(str(question_key or 'preference').replace('_', ' ').split())
    return _GENERIC_QUESTION_TEMPLATES.get(lang, _GENERIC_QUESTION_TEMPLATES['en']).format(label=label)


def _is_valid_place_id(value):
    if type(value) is not str or not value or len(value) > 64:
        return False
    parts = value.split('_')
    if len(parts) < 3 or parts[0] != 'pl' or len(parts[1]) != 2:
        return False
    if not all('a' <= ch <= 'z' for ch in parts[1]):
        return False
    return all(part and all(('a' <= ch <= 'z') or ('0' <= ch <= '9') for ch in part) for part in parts[2:])


def _coerce_fact_value(raw):
    if isinstance(raw, FactValue):
        return raw
    if not isinstance(raw, dict):
        return FactValue(status='unknown')
    status = raw.get('status', 'unknown')
    if status not in CONSTRAINT_RESULTS:
        status = 'unknown'
    # Accept both generic `value` and LioPicksOverlay `LioFactRecord.hours`.
    value = raw.get('value')
    if value is None and 'hours' in raw:
        value = raw.get('hours')
    return FactValue(
        value=value,
        status=status,
        verified_on=raw.get('verified_on'),
        review_due_on=raw.get('review_due_on'),
        reason_key=raw.get('reason_key') or raw.get('reason'),
    )


def _overlay_entries(overlay):
    """Normalize a `g2c-picks-overlay.1` dict, plain `{place_id: entry}` map, or Candidate list."""
    if not overlay:
        return {}, ()
    if isinstance(overlay, dict):
        if overlay.get('schema') == 'g2c-picks-overlay.1':
            raw_entries = overlay.get('entries')
            return (raw_entries if isinstance(raw_entries, dict) else {}), ()
        return overlay, ()
    if isinstance(overlay, (list, tuple)):
        return {}, tuple(overlay)
    return {}, ()


def _places_from_evidence(evidence):
    """Extract trusted place dicts from `place_search` / `place_detail` ToolResult JSON payloads."""
    found = []
    for raw in evidence or ():
        if not isinstance(raw, str):
            continue
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        results = payload.get('results') if isinstance(payload, dict) else None
        for entry in results if isinstance(results, list) else ():
            if not isinstance(entry, dict):
                continue
            if entry.get('name') not in ('place_search', 'place_detail'):
                continue
            body = entry.get('result')
            if not isinstance(body, dict) or body.get('outcome') != 'ok':
                continue
            rows = body.get('places')
            for place in rows if isinstance(rows, list) else ():
                if isinstance(place, dict):
                    found.append(place)
    return found


def _candidate_from_record(place_id, entry, *, default_rank=0, place_meta=None):
    if isinstance(entry, Candidate):
        return entry if _is_valid_place_id(entry.id) else None
    if not _is_valid_place_id(place_id) or not isinstance(entry, dict):
        return None
    raw_facts = entry.get('facts') if isinstance(entry.get('facts'), dict) else {}
    facts = {k: _coerce_fact_value(v) for k, v in raw_facts.items() if isinstance(k, str) and k.strip()}
    if isinstance(place_meta, dict) and isinstance(place_meta.get('facts'), dict):
        for k, v in place_meta['facts'].items():
            if isinstance(k, str) and k.strip() and k not in facts:
                facts[k] = _coerce_fact_value(v)
    reasons = entry.get('reason_keys')
    if isinstance(reasons, (list, tuple)):
        reason_keys = tuple(r for r in reasons if isinstance(r, str) and r.strip())[:2]
    elif entry.get('editorial_reason'):
        reason_keys = (str(entry['editorial_reason']).strip()[:80],)
    elif entry.get('editorial_recommended'):
        reason_keys = ('editorial_recommended',)
    else:
        reason_keys = ('matched_candidate',)
    tradeoff = entry.get('tradeoff')
    if not isinstance(tradeoff, str) or not tradeoff.strip():
        tradeoff = 'Confirm live details before booking or heading out.'
    tradeoff = ' '.join(tradeoff.split())[:80]
    rank = entry.get('rank', default_rank)
    if isinstance(rank, bool) or not isinstance(rank, int):
        rank = default_rank
    alt_when = entry.get('alt_when')
    if isinstance(alt_when, str):
        alt_when = ' '.join(alt_when.split())[:80] or None
    else:
        alt_when = None
    return Candidate(
        id=place_id,
        facts=facts,
        reason_keys=reason_keys or ('matched_candidate',),
        tradeoff=tradeoff,
        rank=rank,
        alt_when=alt_when,
    )


def candidates_from_evidence(evidence, *, overlay=None):
    """Build deterministic `Candidate` tuples by joining trusted `place_search` / `place_detail` results with `LioPicksOverlay`.

    - Never invents `pl_...` IDs, facts, or verification windows.
    - When `evidence` supplies places, filters overlay records strictly to places returned by this turn's lookups
      (matching by `place_id`/`id`, or by `name_zh` / `official_name_en` when an overlay entry declares it).
    - Missing/unverified/expired facts stay `'unknown'` inside `evaluate_candidates`.
    """
    overlay_map, overlay_list = _overlay_entries(overlay)
    places = _places_from_evidence(evidence)
    if not places:
        return ()
    out, seen = [], set()

    if overlay_list:
        by_id = {}
        for idx, item in enumerate(overlay_list):
            if isinstance(item, Candidate):
                by_id[item.id] = (item, idx)
            elif isinstance(item, dict):
                cid = item.get('id') or item.get('place_id')
                if isinstance(cid, str):
                    by_id[cid] = (item, idx)
        for place in places:
            pid = place.get('place_id') or place.get('id')
            if pid in by_id and pid not in seen:
                entry, rank = by_id[pid]
                cand = _candidate_from_record(pid, entry, default_rank=rank, place_meta=place)
                if cand is not None:
                    seen.add(cand.id)
                    out.append(cand)
        return tuple(out)

    # Index optional name_zh / official_name_en aliases on overlay entries for AMap place_search results without `place_id`.
    # Exclude ambiguous keys shared by 2+ distinct place_ids so chain branches never cross-bind facts.
    by_name = {}
    ambiguous_names = set()
    for pid, entry in overlay_map.items():
        if isinstance(entry, dict):
            for key in ('name_zh', 'official_name_en'):
                val = entry.get(key)
                if isinstance(val, str) and val.strip():
                    alias = val.strip()
                    if alias in ambiguous_names:
                        continue
                    prev = by_name.get(alias)
                    if prev is not None and prev != pid:
                        del by_name[alias]
                        ambiguous_names.add(alias)
                    else:
                        by_name[alias] = pid

    for idx, place in enumerate(places):
        pid = place.get('place_id') or place.get('id')
        if not _is_valid_place_id(pid):
            name_zh = place.get('name_zh')
            name_key = name_zh.strip() if isinstance(name_zh, str) and name_zh.strip() else None
            if name_key is not None and name_key in by_name:
                pid = by_name[name_key]
            elif name_key not in ambiguous_names:
                eng = place.get('official_name_en')
                eng_val = eng.get('value') if isinstance(eng, dict) else eng
                eng_key = eng_val.strip() if isinstance(eng_val, str) and eng_val.strip() else None
                if eng_key is not None and eng_key in by_name:
                    pid = by_name[eng_key]
        if not _is_valid_place_id(pid) or pid in seen:
            continue
        entry = overlay_map.get(pid)
        if entry is None:
            entry = place if isinstance(place.get('facts'), dict) else {}
        cand = _candidate_from_record(pid, entry, default_rank=idx, place_meta=place)
        if cand is not None:
            seen.add(cand.id)
            out.append(cand)

    return tuple(out)


def decide_from_evidence(evidence, hard_constraints, *, as_of, overlay=None):
    """Connect trusted tool evidence + optional `LioPicksOverlay` directly into `evaluate_candidates`."""
    candidates = candidates_from_evidence(evidence, overlay=overlay)
    return evaluate_candidates(candidates, hard_constraints, as_of=as_of)
