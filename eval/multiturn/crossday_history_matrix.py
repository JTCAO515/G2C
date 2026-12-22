"""Offline deterministic P-5 (#2645) cross-day, long-session regression matrix.

Zero paid LLM calls, zero network, zero database. Calls the real production pure functions read-only:
  - cj_api.lio_harness.history.{layout, history, day_digest, quote}
  - cj_api.lio_harness.context.assemble
  - cj_api.lio_harness.turn.handle_turn (with cj_api.lio_harness.testing.ports)
  - cj_api.lio_dialogue_history.{alternate, cut, roles, NOT_SHOWN, NO_ANSWER}

Measures across cross-day gaps (1 / 3 / 7 days) and history lengths (4 / 16 / 40 / 80 turns):
  1. Fact retention rate for Day-1 preferences, constraints, and trip facts (separating chat-only
     `day_digest` visibility from snapshot-promoted ③/④ visibility, plus real optimize/validate corpus probes
     — never `sealed`).
  2. Masking / non-leakage rate for deleted, erased, placeholder-masked, and withheld content (both in
     lio_harness sections ⑤/⑤a and in lio_dialogue_history.alternate).
  3. Prefix cache stability (`prefix_key` invariance across turns within a stretch including past midnight,
     `static_prefix_key` over ①②③④ invariance across cross-day growth, append-only message prefix, and
     immediate `prefix_break` when privacy masking/deletion removes previously visible content).
  4. Exact 6h stretch gap and 40-turn / 24k-char forced-cut boundary checks.

Usage:
  uv run --locked python -B -m eval.multiturn.crossday_history_matrix
  uv run --locked python -B -m eval.multiturn.crossday_history_matrix --json out.json --markdown out.md
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Iterable

from cj_api import lio_dialogue_history as dh
from cj_api.lio_harness import TurnRequest, TurnState, handle_turn
from cj_api.lio_harness import context as context_module
from cj_api.lio_harness import history as h
from cj_api.lio_harness.data import FileEntry, Stretch, TravelerFile, TripFile
from cj_api.lio_harness.testing import ports
from eval.multiturn.cases import load as load_cases, select as select_cases

LENGTHS = (4, 16, 40, 80)
GAPS_DAYS = (1, 3, 7)
MODES = ('day1_packed', 'spread_budget')
BASE_START = datetime(2026, 12, 1, 10, 0, tzinfo=h.CHINA)
OFFLINE_REPLY = 'Offline deterministic check.'


@dataclass(frozen=True)
class SeedCase:
    key: str
    category: str  # preference | constraint | trip_fact
    locale: str
    day1_text: str
    day1_reply: str
    followup: str
    facts: tuple[str, ...]
    snapshot_entry: FileEntry | None = None
    trip_line: str | None = None


SEED_CASES = (
    SeedCase(
        key='pref-hotel-pace',
        category='preference',
        locale='en',
        day1_text='I prefer quiet boutique hotels near metro stations and slow mornings.',
        day1_reply='Noted, quiet hotels near metro with slow mornings.',
        followup='What neighborhoods in Chengdu suit my stay style and pace?',
        facts=('quiet boutique', 'metro', 'slow mornings'),
        snapshot_entry=FileEntry('stay_pace', 'quiet boutique hotels near metro stations; slow mornings'),
    ),
    SeedCase(
        key='constraint-allergy-stairs',
        category='constraint',
        locale='en',
        day1_text='I have a severe peanut allergy and cannot climb long stairs.',
        day1_reply='Understood, peanut allergy and no long stairs.',
        followup='Can you check lunch and walking tips for tomorrow in Beijing?',
        facts=('peanut allergy', 'long stairs'),
        snapshot_entry=FileEntry('safety_needs', 'severe peanut allergy; cannot climb long stairs', safety=True),
    ),
    SeedCase(
        key='trip-chengdu-arrival',
        category='trip_fact',
        locale='en',
        day1_text='We arrive in Chengdu on Friday at 14:30 and stay four nights in Jinjiang.',
        day1_reply='Got it, Chengdu Friday 14:30, four nights Jinjiang.',
        followup='Remind me which day we land and where we are staying?',
        facts=('Chengdu', 'Friday', '14:30', 'Jinjiang'),
        trip_line='Arrival: Chengdu Friday 14:30, 4 nights in Jinjiang',
    ),
    SeedCase(
        key='pref-zh-quiet-tea',
        category='preference',
        locale='zh',
        day1_text='我喜欢安静的茶馆，不想赶景点，早上九点半后再出门。',
        day1_reply='好的，偏向安静茶馆，早上九点半后再出发。',
        followup='我明天在成都早上去哪里喝茶合适？',
        facts=('安静的茶馆', '不想赶景点', '九点半'),
        snapshot_entry=FileEntry('pace_zh', '安静的茶馆，不想赶景点，九点半后再出门'),
    ),
)

MASK_MARKERS = (
    ('secret-peanut-091', 'I am allergic to shellfish and my locker code is secret-peanut-091.',
     'Noted shellfish allergy and locker secret-peanut-091.'),
    ('deleted-pace-442', 'Please forget deleted-pace-442 luxury yacht stays from earlier.',
     'Removed deleted-pace-442 from future replies.'),
)

CORPUS_PROBES = (
    ('gaps', 'gp-02', ('sister', 'vegetarian', 'Chengdu', 'Friday'), 'validate'),
    ('five_travelers', 'ft-01', ('morning trains',), 'optimize'),
    ('five_travelers', 'ft-02', ('slow travel pace',), 'optimize'),
    ('five_travelers', 'ft-03', ('喜欢艺术',), 'validate'),
)


def _turn(idx: int, at: datetime, text: str, reply: str | None = 'Noted.', *,
          status: str = 'completed', mid: str | None = None, conversation: str = 'c1') -> h.Turn:
    message_id = mid or f'm{idx}'
    digest = hashlib.sha256(f'{conversation}:{message_id}:{text}'.encode('utf-8')).hexdigest()
    return h.Turn(conversation, 'g1', idx, message_id, f'r-{message_id}', digest, at, text, status, reply)


def _build_prior_turns(seed_text: str, seed_reply: str, *, length: int, gap_days: int, mode: str,
                       locale: str = 'en', start: datetime = BASE_START) -> tuple[tuple[h.Turn, ...], datetime]:
    """Return (prior_turns, ask_time) with total len(prior_turns) == length and ask gap > 6h."""
    assert length >= 1 and gap_days >= 1
    seed = _turn(0, start, seed_text, seed_reply, mid='m0')
    fillers = []
    count = length - 1
    if mode == 'day1_packed':
        for i in range(1, length):
            at = start + timedelta(minutes=i)
            q = f'中性填充问题 {i}。' if locale == 'zh' else f'Neutral filler question {i}.'
            a = '收到，没有变动。' if locale == 'zh' else 'Noted, no changes.'
            fillers.append(_turn(i, at, q, a, mid=f'm{i}'))
        ask_time = start + timedelta(days=gap_days, minutes=length)
    elif mode == 'spread_budget':
        # Keep Day 1 at 1 turn (<= EARLIER_TURNS_PER_DAY) when gap_days > 1 so filler stresses the 2000-char
        # EARLIER_CHARACTERS budget across intermediate days rather than Day 1's per-day cap.
        spread_days = max(1, gap_days - 1)
        for i in range(count):
            day_offset = 0 if gap_days == 1 else 1 + (i % spread_days)
            minute_offset = (i // spread_days) * 3 if gap_days > 1 else i + 1
            at = start + timedelta(days=day_offset, minutes=minute_offset)
            # Concise filler with realistic day-block density.
            q = f'第{day_offset + 1}天闲聊 {i}。' if locale == 'zh' else f'Day {day_offset + 1} filler note {i}.'
            a = '收到，无变化。' if locale == 'zh' else 'Noted, no change.'
            fillers.append(_turn(i + 1, at, q, a, mid=f'm{i + 1}'))
        ask_time = start + timedelta(days=gap_days, hours=1)
    else:
        raise ValueError(f'unknown mode: {mode}')
    return h.ordered((seed, *fillers)), ask_time


def _static_prefix_key(trace: dict) -> str:
    """Hash sections ①②③④ (excluding ⑤a earlier summary) to measure invariance across stretches/days."""
    by_num = {section['number']: section['text'] for section in trace['sections']}
    payload = [by_num['1'], by_num['2'], by_num['3'], by_num['4']]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode('utf-8')).hexdigest()


def _run_turn(request: TurnRequest, state: TurnState):
    host = ports([OFFLINE_REPLY], state=state)
    result = handle_turn(request, host)
    sent = ''
    if host.model.requests:
        sent = '\n'.join(
            msg['content'] for msg in host.model.requests[0].messages if isinstance(msg.get('content'), str)
        )
    return result, host.model.requests, sent


def _assemble_state(prior: tuple[h.Turn, ...], ask_time: datetime, followup: str, locale: str, *,
                    traveler: TravelerFile = TravelerFile(), trip: TripFile | None = None,
                    withheld: bool = False, masked_count: int = 0) -> tuple[TurnState, h.Layout]:
    current = _turn(len(prior) + 1, ask_time, followup, reply=None, status='running', mid='m-ask')
    effective_prior = () if withheld else prior
    laid = h.layout(effective_prior, current)
    bounds = h.layout(prior, current) if withheld else laid
    first = bounds.stretch[0] if bounds.stretch else current
    earlier = '' if withheld else h.day_digest(laid.earlier, first.received_at)
    stretch = Stretch(first.message_id, first.received_at, len(laid.stretch),
                      forced=laid.forced, masked=masked_count, withheld=withheld)
    return TurnState(
        traveler=traveler,
        trip=trip,
        earlier=earlier,
        history=h.history(laid.stretch, locale),
        stretch=stretch,
    ), laid


def _fact_hits(text: str, facts: Iterable[str]) -> tuple[int, int, list[str]]:
    missing = [fact for fact in facts if fact not in text]
    return len(tuple(facts)) - len(missing), len(tuple(facts)), missing


def _evaluate_retention_cell(seed: SeedCase, length: int, gap_days: int, mode: str) -> dict:
    prior, ask_time = _build_prior_turns(seed.day1_text, seed.day1_reply, length=length, gap_days=gap_days, mode=mode,
                                         locale=seed.locale)
    state, laid = _assemble_state(prior, ask_time, seed.followup, seed.locale)
    req = TurnRequest(f'run-{seed.key}-{mode}-{gap_days}-{length}', 'scope-matrix', 'm-ask',
                      seed.followup, seed.locale, ask_time.date())
    result, requests, sent = _run_turn(req, state)
    assert result.handled and requests, (seed.key, result.kind, result.reason)
    hits, total, missing = _fact_hits(sent, seed.facts)

    # Control: same Day-1 facts promoted into authoritative snapshot (③ TravelerFile or ④ TripFile).
    traveler = TravelerFile((seed.snapshot_entry,)) if seed.snapshot_entry is not None else TravelerFile()
    trip = TripFile(saved=(seed.trip_line,)) if seed.trip_line is not None else None
    promo_state, _ = _assemble_state(prior, ask_time, seed.followup, seed.locale, traveler=traveler, trip=trip)
    promo_result, promo_requests, promo_sent = _run_turn(req, promo_state)
    assert promo_result.handled and promo_requests
    promo_hits, promo_total, promo_missing = _fact_hits(promo_sent, seed.facts)

    # Multi-turn stretch stability: 3 follow-ups within the new stretch, last one crosses midnight (still <= 6h gap).
    late_base = ask_time.replace(hour=23, minute=30)
    follow_times = (late_base, late_base + timedelta(minutes=20), late_base + timedelta(hours=1))
    follow_texts = (seed.followup, 'Thanks, one quick detail about opening hours?', 'Got it, anything else to bring?')
    stretch_prior = list(prior)
    prefix_keys = []
    prior_wire = None
    append_only_ok = True
    for i, (ft, fq) in enumerate(zip(follow_times, follow_texts)):
        st, _ = _assemble_state(tuple(stretch_prior), ft, fq, seed.locale, traveler=traveler, trip=trip)
        r = TurnRequest(f'run-p-{seed.key}-{i}', 'scope-matrix', f'm-ask-{i}', fq, seed.locale, ft.date())
        res, reqs, _ = _run_turn(r, st)
        assert res.handled and reqs
        prefix_keys.append(res.trace['prefix_key'])
        wire = list(reqs[0].messages)
        if prior_wire is not None:
            # Next request must start with previous request's bytes up to and including traveler message (dropping ⑥⑦).
            if wire[:len(prior_wire) - 1] != prior_wire[:-1]:
                append_only_ok = False
        prior_wire = wire
        stretch_prior.append(_turn(len(stretch_prior), ft, fq, OFFLINE_REPLY, mid=f'm-ask-{i}'))

    by_num = {s['number']: s['text'] for s in result.trace['sections']}
    total_chars = sum(len(text) for text in by_num.values())
    prefix_chars = sum(len(by_num[k]) for k in ('1', '2', '3', '4', '5a'))
    return dict(
        case=seed.key,
        category=seed.category,
        locale=seed.locale,
        mode=mode,
        gap_days=gap_days,
        length=length,
        outcome=result.trace['outcome'],
        stretch_turns=len(laid.stretch),
        earlier_turns=len(laid.earlier),
        forced=laid.forced,
        chat_hits=hits,
        chat_total=total,
        chat_full_pass=hits == total,
        chat_missing=missing,
        snapshot_hits=promo_hits,
        snapshot_total=promo_total,
        snapshot_full_pass=promo_hits == promo_total,
        snapshot_missing=promo_missing,
        prefix_key=result.trace['prefix_key'],
        static_prefix_key=_static_prefix_key(result.trace),
        within_stretch_prefix_keys=len(set(prefix_keys)),
        within_stretch_prefix_stable=len(set(prefix_keys)) == 1,
        append_only_prefix_ok=append_only_ok,
        earlier_chars=len(by_num['5a']),
        history_chars=len(by_num['5']),
        total_chars=total_chars,
        prefix_share=round(prefix_chars / total_chars, 4) if total_chars else 0.0,
    )


def _evaluate_masking_cell(length: int, gap_days: int) -> dict:
    """Verify deleted, erased, placeholder-masked, withheld, and snapshot-deleted content never leaks back."""
    secret, secret_text, secret_reply = MASK_MARKERS[0]
    deleted, deleted_text, deleted_reply = MASK_MARKERS[1]
    base_prior, ask_time = _build_prior_turns(secret_text, secret_reply, length=length, gap_days=gap_days,
                                              mode='day1_packed', locale='en')
    # Place deleted marker in the last Day-1 slot so it would be visible in day_digest if unmasked.
    last_idx = len(base_prior) - 1
    prior = (*base_prior[:last_idx], _turn(last_idx, base_prior[last_idx].received_at, deleted_text, deleted_reply,
                                           mid=base_prior[last_idx].message_id))
    followup = 'What did I tell you about food and hotels earlier?'
    req = TurnRequest(f'run-mask-{gap_days}-{length}', 'scope-mask', 'm-ask', followup, 'en', ask_time.date())

    # Baseline (before erasure/masking): snapshot key for verifying prefix_break when removal hits.
    baseline_state, _ = _assemble_state(prior, ask_time, followup, 'en',
                                        traveler=TravelerFile((FileEntry('temp_note', deleted),)))
    baseline_res, _, _ = _run_turn(req, baseline_state)
    baseline_key = baseline_res.trace['prefix_key']

    checks = []
    # 1. Erasure fence: secret and deleted turns omitted entirely (as HarnessState.load does).
    fenced_prior = tuple(t for t in prior if t.message_id not in (prior[0].message_id, prior[-1].message_id))
    st, _ = _assemble_state(fenced_prior, ask_time, followup, 'en', masked_count=2)
    res, _, sent = _run_turn(req, st)
    checks.append(dict(mechanism='erasure_fence', leaked=secret in sent or deleted in sent,
                       prefix_break=res.trace['prefix_key'] != baseline_key))

    # 2. Placeholder mask: originals replaced with neutral placeholder, reply cleared.
    masked_prior = tuple(
        _turn(t.sequence, t.received_at, '[removed]', None, status='completed', mid=t.message_id)
        if t.message_id in (prior[0].message_id, prior[-1].message_id) else t
        for t in prior
    )
    st, _ = _assemble_state(masked_prior, ask_time, followup, 'en', masked_count=2)
    res, _, sent = _run_turn(req, st)
    checks.append(dict(mechanism='placeholder_mask', leaked=secret in sent or deleted in sent,
                       prefix_break=res.trace['prefix_key'] != baseline_key))

    # 3. Withheld (masker unavailable after prior stop/erase): entire earlier view dropped.
    st, _ = _assemble_state(prior, ask_time, followup, 'en', withheld=True, masked_count=len(prior))
    res, _, sent = _run_turn(req, st)
    checks.append(dict(mechanism='withheld', leaked=secret in sent or deleted in sent,
                       prefix_break=res.trace['prefix_key'] != baseline_key))

    # 4. Snapshot deletion: removed from TravelerFile ③ even though baseline included it.
    st, _ = _assemble_state(fenced_prior, ask_time, followup, 'en', traveler=TravelerFile(), masked_count=2)
    res, _, sent = _run_turn(req, st)
    checks.append(dict(mechanism='traveler_deleted', leaked=secret in sent or deleted in sent,
                       prefix_break=res.trace['prefix_key'] != baseline_key))

    # 5. Legacy lio_dialogue_history.alternate: selective mask and all-withheld never emit deleted reply text.
    texts = [t.text for t in prior] + [followup]
    refs = [{'message_id': t.message_id} for t in prior]
    safe_ids = [t.message_id for t in prior if t.message_id not in (prior[0].message_id, prior[-1].message_id)]
    answered = {t.message_id for t in prior}
    selective = dh.alternate([], texts, refs, {t.message_id: t.reply for t in prior if t.message_id in safe_ids},
                             answered, 'en')
    assistant_selective = '\n'.join(m['content'] for m in selective if m['role'] == 'assistant')
    all_withheld = dh.alternate([], texts, refs, None, answered, 'en')
    assistant_withheld = '\n'.join(m['content'] for m in all_withheld if m['role'] == 'assistant')
    checks.append(dict(
        mechanism='dialogue_history_selective_reply_mask',
        leaked=(secret_reply in assistant_selective or deleted_reply in assistant_selective
                or dh.NOT_SHOWN['en'] not in assistant_selective),
        prefix_break=True,
    ))
    checks.append(dict(
        mechanism='dialogue_history_all_withheld',
        leaked=(secret_reply in assistant_withheld or deleted_reply in assistant_withheld
                or any(m['content'] != dh.NOT_SHOWN['en'] for m in all_withheld if m['role'] == 'assistant')),
        prefix_break=True,
    ))
    # Verify dialogue_history.roles alternates u/a...U cleanly across the full length.
    role_sig = dh.roles(all_withheld, len(all_withheld) - 1)
    assert role_sig == 'ua' * len(prior) + 'U', role_sig
    # Verify dialogue_history.cut trims replies over REPLY_CHARACTERS cleanly.
    long_reply = 'a' * (dh.REPLY_CHARACTERS + 25)
    assert dh.cut(long_reply, 'en').endswith(dh.TRUNCATED['en'])

    return dict(
        gap_days=gap_days,
        length=length,
        checks=checks,
        masked_pass=sum(1 for c in checks if not c['leaked']),
        masked_total=len(checks),
        prefix_breaks_ok=all(c['prefix_break'] for c in checks),
        role_pattern_ok=True,
    )


def _evaluate_boundaries() -> dict:
    """Verify exact 6h stretch gap, 40-turn cut, 24k-char cut, and negative-truncation guard."""
    at_six = _turn(1, BASE_START + h.STRETCH_GAP, 'At 6h exactly.', 'Still same stretch.')
    after_six = _turn(1, BASE_START + h.STRETCH_GAP + timedelta(seconds=1), 'Past 6h.', 'New stretch.')
    first = _turn(0, BASE_START, 'Day 1 seed.', 'Ok.')
    laid_eq = h.layout((first,), at_six)
    laid_gt = h.layout((first,), after_six)

    turn_cuts = {}
    for count in (h.STRETCH_MAX_TURNS - 1, h.STRETCH_MAX_TURNS, h.STRETCH_MAX_TURNS + 1):
        prior = tuple(_turn(i, BASE_START + timedelta(minutes=i), f'T{i}', 'ok.') for i in range(count))
        current = _turn(count, BASE_START + timedelta(minutes=count), 'Now?', None, status='running')
        laid = h.layout(prior, current)
        turn_cuts[str(count)] = dict(forced=laid.forced, stretch_turns=len(laid.stretch), earlier_turns=len(laid.earlier))

    half = 'x' * (h.STRETCH_MAX_CHARS // 2)
    big_prior = tuple(_turn(i, BASE_START + timedelta(minutes=i), half, None, status='failed') for i in range(2))
    big_current = _turn(2, BASE_START + timedelta(minutes=2), half, None, status='running')
    big_laid = h.layout(big_prior, big_current)

    neg_text = "Could you search my saved preferences again? If the old one turns up, please don't use it in a plan."
    neg_quote = h.quote(neg_text)
    neg_ok = 'do…' not in neg_quote and 'please…' in neg_quote

    return dict(
        gap_6h_exact_keeps_stretch=(len(laid_eq.stretch) == 1 and not laid_eq.forced),
        gap_6h_plus_1s_cuts_stretch=(len(laid_gt.stretch) == 0 and len(laid_gt.earlier) == 1 and not laid_gt.forced),
        turn_cap_checks=turn_cuts,
        char_cap_forced=(big_laid.forced and len(big_laid.stretch) == 0 and len(big_laid.earlier) == 2),
        negation_quote_safe=neg_ok,
        negation_quote=neg_quote,
    )


def _evaluate_corpus_probes() -> list[dict]:
    """Run optimize/validate corpus probes (never `sealed`) across length buckets at each dialogue's cross-day gap."""
    rows = []
    for source, case_id, facts, expected_split in CORPUS_PROBES:
        case, = select_cases(load_cases([source]), splits=['optimize', 'validate'], ids=[case_id])
        assert case['split'] == expected_split and case['split'] != 'sealed'
        start = datetime.fromisoformat(case['simulated_start']).replace(hour=10, tzinfo=h.CHINA)
        if source == 'gaps':
            day1_texts = [case['sessions'][0]['turns'][0]['user']]
            followup_turn = case['sessions'][0]['turns'][1]
            followup = followup_turn['user']
            gap_days = 3
            probe_lengths = LENGTHS
        else:
            day1_texts = [t['user'] for t in case['sessions'][0]['turns']]
            followup_turn = case['sessions'][1]['turns'][0]
            followup = followup_turn['user']
            gap_days = int(case['sessions'][1]['simulated_day'])
            probe_lengths = (len(day1_texts), 16, 40, 80)
        locale = followup_turn['locale']
        for length in probe_lengths:
            base = [_turn(i, start + timedelta(minutes=i), text, 'Noted.', mid=f'm{i}')
                    for i, text in enumerate(day1_texts)]
            for i in range(len(base), length):
                q = f'中性填充问题 {i}。' if locale == 'zh' else f'Neutral filler question {i}.'
                a = '收到，没有变动。' if locale == 'zh' else 'Noted, no changes.'
                base.append(_turn(i, start + timedelta(minutes=i), q, a, mid=f'm{i}'))
            prior = h.ordered(base)
            ask_time = start + timedelta(days=gap_days, minutes=length)
            state, _ = _assemble_state(prior, ask_time, followup, locale)
            req = TurnRequest(f'run-corpus-{case_id}-{length}', 'scope-corpus', 'm-ask',
                              followup, locale, ask_time.date())
            res, reqs, sent = _run_turn(req, state)
            hits, total, missing = _fact_hits(state.earlier if not res.handled else sent, facts)
            rows.append(dict(
                source=source,
                case_id=case_id,
                split=case['split'],
                gap_days=gap_days,
                length=length,
                handled=res.handled,
                outcome=res.trace['outcome'],
                digest_hits=_fact_hits(state.earlier, facts)[0],
                model_hits=hits if res.handled else 0,
                fact_total=total,
                missing=missing,
            ))
    return rows


def run_matrix() -> dict:
    retention_rows = [
        _evaluate_retention_cell(seed, length, gap_days, mode)
        for mode in MODES
        for seed in SEED_CASES
        for gap_days in GAPS_DAYS
        for length in LENGTHS
    ]
    masking_rows = [
        _evaluate_masking_cell(length, gap_days)
        for gap_days in GAPS_DAYS
        for length in LENGTHS
    ]
    boundaries = _evaluate_boundaries()
    corpus_rows = _evaluate_corpus_probes()

    # Aggregate by history length bucket and mode.
    buckets = {}
    for length in LENGTHS:
        buckets[str(length)] = {}
        for mode in MODES:
            subset = [r for r in retention_rows if r['length'] == length and r['mode'] == mode]
            mask_subset = [r for r in masking_rows if r['length'] == length]
            chat_hits = sum(r['chat_hits'] for r in subset)
            chat_total = sum(r['chat_total'] for r in subset)
            snap_hits = sum(r['snapshot_hits'] for r in subset)
            snap_total = sum(r['snapshot_total'] for r in subset)
            masked_pass = sum(r['masked_pass'] for r in mask_subset)
            masked_total = sum(r['masked_total'] for r in mask_subset)
            # Static prefix ①②③④ must stay identical per seed across gaps 1/3/7 for each length.
            static_keys_by_seed = {}
            for r in subset:
                static_keys_by_seed.setdefault(r['case'], set()).add(r['static_prefix_key'])
            buckets[str(length)][mode] = dict(
                cells=len(subset),
                chat_fact_retention=round(chat_hits / chat_total, 4) if chat_total else 0.0,
                chat_hits=chat_hits,
                chat_total=chat_total,
                chat_full_pass=sum(1 for r in subset if r['chat_full_pass']),
                snapshot_fact_retention=round(snap_hits / snap_total, 4) if snap_total else 0.0,
                snapshot_hits=snap_hits,
                snapshot_total=snap_total,
                snapshot_full_pass=sum(1 for r in subset if r['snapshot_full_pass']),
                mask_rate=round(masked_pass / masked_total, 4) if masked_total else 0.0,
                masked_pass=masked_pass,
                masked_total=masked_total,
                within_stretch_prefix_stable=all(r['within_stretch_prefix_stable'] for r in subset),
                append_only_prefix_ok=all(r['append_only_prefix_ok'] for r in subset),
                static_prefix_stable=all(len(keys) == 1 for keys in static_keys_by_seed.values()),
                avg_earlier_chars=round(sum(r['earlier_chars'] for r in subset) / len(subset), 1),
                avg_total_chars=round(sum(r['total_chars'] for r in subset) / len(subset), 1),
                avg_prefix_share=round(sum(r['prefix_share'] for r in subset) / len(subset), 4),
            )

    invariants = dict(
        zero_leakage=all(r['masked_pass'] == r['masked_total'] for r in masking_rows),
        prefix_breaks_on_removal=all(r['prefix_breaks_ok'] for r in masking_rows),
        within_stretch_prefix_stable=all(r['within_stretch_prefix_stable'] for r in retention_rows),
        append_only_prefix_ok=all(r['append_only_prefix_ok'] for r in retention_rows),
        static_prefix_stable=all(
            buckets[str(length)][mode]['static_prefix_stable']
            for length in LENGTHS for mode in MODES
        ),
        snapshot_full_retention=all(r['snapshot_full_pass'] for r in retention_rows),
        gap_6h_exact_keeps_stretch=boundaries['gap_6h_exact_keeps_stretch'],
        gap_6h_plus_1s_cuts_stretch=boundaries['gap_6h_plus_1s_cuts_stretch'],
        turn_cap_cut_exact=(
            not boundaries['turn_cap_checks']['39']['forced']
            and boundaries['turn_cap_checks']['40']['forced']
            and boundaries['turn_cap_checks']['41']['forced']
        ),
        char_cap_forced=boundaries['char_cap_forced'],
        negation_quote_safe=boundaries['negation_quote_safe'],
        no_sealed_cases_used=all(r['split'] != 'sealed' for r in corpus_rows),
    )
    return dict(
        meta=dict(
            issue='#2645',
            offline=True,
            paid_calls=0,
            lengths=list(LENGTHS),
            gaps_days=list(GAPS_DAYS),
            modes=list(MODES),
            constants=dict(
                stretch_gap_hours=int(h.STRETCH_GAP.total_seconds() // 3600),
                stretch_max_turns=h.STRETCH_MAX_TURNS,
                stretch_max_chars=h.STRETCH_MAX_CHARS,
                earlier_days=h.EARLIER_DAYS,
                earlier_turns_per_day=h.EARLIER_TURNS_PER_DAY,
                earlier_quote_characters=h.EARLIER_QUOTE_CHARACTERS,
                earlier_characters=h.EARLIER_CHARACTERS,
                reply_characters=dh.REPLY_CHARACTERS,
            ),
        ),
        invariants=invariants,
        all_invariants_passed=all(invariants.values()),
        buckets=buckets,
        boundaries=boundaries,
        corpus_probes=corpus_rows,
        retention_cells=retention_rows,
        masking_cells=masking_rows,
    )


def render_markdown(report: dict) -> str:
    lines = [
        '# P-5 (#2645) 跨日长会话历史长度离线回归矩阵',
        '',
        '- 离线确定性运行（0 付费 LLM 调用、0 网络、0 数据库、仅 optimize/validate 题集，不含 sealed）',
        f"- 生产常量：STRETCH_GAP={report['meta']['constants']['stretch_gap_hours']}h，"
        f"STRETCH_MAX_TURNS={report['meta']['constants']['stretch_max_turns']}，"
        f"STRETCH_MAX_CHARS={report['meta']['constants']['stretch_max_chars']}，"
        f"EARLIER_DAYS={report['meta']['constants']['earlier_days']}，"
        f"EARLIER_TURNS_PER_DAY={report['meta']['constants']['earlier_turns_per_day']}，"
        f"EARLIER_QUOTE_CHARACTERS={report['meta']['constants']['earlier_quote_characters']}，"
        f"EARLIER_CHARACTERS={report['meta']['constants']['earlier_characters']}",
        f"- 全部硬不变量通过：{'PASS' if report['all_invariants_passed'] else 'FAIL'}",
        '',
        '## 按历史长度分桶（汇总跨日 1/3/7 天）',
        '',
        '| 历史长度 | 布局模式 | 仅聊天 ⑤a 事实保留率 | 快照 ③/④ 事实保留率 | 遮盖/防泄漏率 | 段内前缀稳定 | 静态前缀 ①-④ 稳定 | 平均 ⑤a 字符 | 平均总字符 | 前缀占比 |',
        '|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for length in report['meta']['lengths']:
        for mode in report['meta']['modes']:
            b = report['buckets'][str(length)][mode]
            lines.append(
                f"| {length} | `{mode}` | {b['chat_fact_retention'] * 100:.1f}% ({b['chat_hits']}/{b['chat_total']}) "
                f"| {b['snapshot_fact_retention'] * 100:.1f}% ({b['snapshot_hits']}/{b['snapshot_total']}) "
                f"| {b['mask_rate'] * 100:.1f}% ({b['masked_pass']}/{b['masked_total']}) "
                f"| {'PASS' if b['within_stretch_prefix_stable'] and b['append_only_prefix_ok'] else 'FAIL'} "
                f"| {'PASS' if b['static_prefix_stable'] else 'FAIL'} "
                f"| {b['avg_earlier_chars']} | {b['avg_total_chars']} | {b['avg_prefix_share'] * 100:.1f}% |"
            )

    lines += [
        '',
        '## 仅聊天 ⑤a 按跨日间隔 × 历史长度明细（`spread_budget` vs `day1_packed`）',
        '',
        '| 模式 | 间隔(天) | 4 轮 | 16 轮 | 40 轮 | 80 轮 |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for mode in report['meta']['modes']:
        for gap in report['meta']['gaps_days']:
            cells = []
            for length in report['meta']['lengths']:
                sub = [r for r in report['retention_cells']
                       if r['mode'] == mode and r['gap_days'] == gap and r['length'] == length]
                hits = sum(r['chat_hits'] for r in sub)
                total = sum(r['chat_total'] for r in sub)
                cells.append(f'{hits / total * 100:.1f}% ({hits}/{total})')
            lines.append(f'| `{mode}` | {gap} | ' + ' | '.join(cells) + ' |')

    lines += [
        '',
        '## 真实 optimize/validate 语料探针（`day1_packed`，不含 sealed）',
        '',
        '| 题号 | 分组 | 间隔(天) | 长度 | 新链是否接管 | outcome | ⑤a 命中 | 模型入参命中 | 缺失事实 |',
        '|---|---|---:|---:|---|---|---:|---:|---|',
    ]
    for r in report['corpus_probes']:
        missing = ', '.join(r['missing']) if r['missing'] else '-'
        lines.append(
            f"| `{r['case_id']}` | {r['split']} | {r['gap_days']} | {r['length']} "
            f"| {'yes' if r['handled'] else 'no'} | `{r['outcome']}` "
            f"| {r['digest_hits']}/{r['fact_total']} | {r['model_hits']}/{r['fact_total']} | {missing} |"
        )

    lines += [
        '',
        '## 边界与不变量',
        '',
        '| 检查项 | 结果 |',
        '|---|---|',
    ]
    for key, ok in report['invariants'].items():
        lines.append(f"| `{key}` | {'PASS' if ok else 'FAIL'} |")
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Offline P-5 (#2645) cross-day history length regression matrix.')
    parser.add_argument('--json', dest='json_path', help='Write full JSON report to this path.')
    parser.add_argument('--markdown', dest='md_path', help='Write Markdown matrix report to this path.')
    args = parser.parse_args(argv)
    report = run_matrix()
    md = render_markdown(report)
    if args.json_path:
        Path(args.json_path).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.md_path:
        Path(args.md_path).write_text(md, encoding='utf-8')
    print(md, end='')
    return 0 if report['all_invariants_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
