"""Warn in CI 14 days before a fact the product serves goes stale (#1757); never blocks a merge.

Reads only the review dates of the fact data the App and the server use:
- knowledge/visitor live entries (entries/, entries-v2/, entries-v3/, names/): expires_on, the day
  readers stop returning the entry;
- the arrival rules (knowledge/arrival, the source of the App and server copies): checked_at + review_every_days for the file and each policy, and each
  policy's valid_until (the official end date; the day after it the rule no longer holds).

Each item gets a due day (the first day it is stale) and its own review period (due day minus the
day it was checked). The warning starts the shorter of 14 days and half that period before the due
day (#1757, agreed with the coordinating thread 2026-11-26): an entry re-checked every 14 days, such
as passport booking rules, warns in its last 7 days instead of from the day it was checked. Inside
that lead time it prints a GitHub ::warning annotation; on or after the due day an ::error annotation. Both show on the run
and the pull request, and a table goes to the job summary when GITHUB_STEP_SUMMARY is set. The exit
code is 0 either way: an expiry is fixed by re-checking the source, not by holding every merge.
It exits 1 only when a listed file cannot be read or a date is not YYYY-MM-DD, as the check is then
blind. Format rules stay with knowledge/visitor/validate*.py; this script does not repeat them.

Usage: python3 -B scripts/fact_expiry.py [--as-of YYYY-MM-DD] [--window 14] [--json]
"""
import argparse
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
WINDOW_DAYS = 14
# Live visitor knowledge; candidates/, examples/ and the other *-candidates/ folders are not served.
VISITOR_DIRS = ('knowledge/visitor/entries', 'knowledge/visitor/entries-v2', 'knowledge/visitor/entries-v3',
                'knowledge/visitor/names')
# The single source since #1730; the App and server copies are generated from it (knowledge/arrival/sync_copies.py).
ARRIVAL_RULES = 'knowledge/arrival/arrival-rules.v1.json'
BUSINESS_RULES = ('knowledge/business/guangzhou.v1.json',)
TRAVEL_RULES = ('knowledge/travel/national.v1.json',)
ATTRACTION_RULES = 'knowledge/attractions/booking-rules.v1.json'
AUTHORIZATION_DEADLINES = 'backend/usage/cj_usage/authorization_deadlines.json'
# JT-approved naturally expired items intentionally left unrenewed pending an upcoming official notice
# (never whitewash their verified dates; report as warnings/deferred rather than blocking CI).
DEFERRED_NATURAL_EXPIRIES = {
    'business.guangzhou.pazhou-transport': 'JT decision 2026-12-28: awaiting 141st Canton Fair (2027-04) police traffic notice',
}


class DataError(Exception):
    pass


@dataclass(frozen=True)
class Item:
    path: str
    id: str
    kind: str    # 'expires' | 'review' | 'policy_end'
    due: str     # first stale day, YYYY-MM-DD
    period: int  # days from the check to the due day; the warning lead is at most half of it


def day(value, where):
    if not isinstance(value, str) or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) is None:
        raise DataError(f'{where}: date must be YYYY-MM-DD, got {value!r}')
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise DataError(f'{where}: {exc}') from exc


def read_json(root, rel):
    try:
        return json.loads((root / rel).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise DataError(f'{rel}: {exc}') from exc


def visitor_items(root):
    items = []
    for folder in VISITOR_DIRS:
        paths = sorted((root / folder).glob('*.json'))
        if not paths:
            raise DataError(f'{folder}: no entry files')
        for path in paths:
            rel = path.relative_to(root).as_posix()
            records = read_json(root, rel)
            if not isinstance(records, list):
                raise DataError(f'{rel}: expected an entry array')
            for index, record in enumerate(records):
                where = f'{rel} entry {index}'
                if not isinstance(record, dict) or not isinstance(record.get('id'), str):
                    raise DataError(f'{where}: no id')
                expires = day(record.get('expires_on'), where)
                checked = day(record.get('checked_on'), where)
                items.append(Item(rel, record['id'], 'expires', expires.isoformat(), (expires - checked).days))
    return items


def arrival_items(root):
    data = read_json(root, ARRIVAL_RULES)
    every = data.get('review_every_days')
    if not isinstance(every, int) or isinstance(every, bool) or every <= 0:
        raise DataError(f'{ARRIVAL_RULES}: review_every_days must be a positive integer')
    review = lambda checked, where: (day(checked, where) + timedelta(days=every)).isoformat()
    items = [Item(ARRIVAL_RULES, 'arrival-rules', 'review', review(data.get('checked_at'), ARRIVAL_RULES), every)]
    for index, policy in enumerate(data.get('policies') or []):
        where = f'{ARRIVAL_RULES} policy {index}'
        name = policy.get('id') if isinstance(policy.get('id'), str) else f'policy {index}'
        checked = policy.get('checked_at')
        items.append(Item(ARRIVAL_RULES, name, 'review', review(checked, where), every))
        if policy.get('valid_until') is not None:
            end = day(policy['valid_until'], where) + timedelta(days=1)
            # An official end date is not a review cycle: the full window applies.
            items.append(Item(ARRIVAL_RULES, name, 'policy_end', end.isoformat(), 2 * WINDOW_DAYS))
    return items


def entry_file_items(root, rels):
    """Collect checked_on/expires_on entries from business and travel knowledge files when present."""
    items = []
    for rel in rels:
        if not (root / rel).exists():
            continue
        data = read_json(root, rel)
        entries = data.get('entries') if isinstance(data, dict) else None
        if not isinstance(entries, list):
            raise DataError(f'{rel}: expected an object with an entries array')
        for index, record in enumerate(entries):
            where = f'{rel} entry {index}'
            if not isinstance(record, dict) or not isinstance(record.get('id'), str):
                raise DataError(f'{where}: no id')
            expires = day(record.get('expires_on'), where)
            checked = day(record.get('checked_on'), where)
            items.append(Item(rel, record['id'], 'expires', expires.isoformat(), (expires - checked).days))
    return items


def attraction_items(root):
    """Collect attraction booking rule review dates from knowledge/attractions/booking-rules.v1.json when present."""
    if not (root / ATTRACTION_RULES).exists():
        return []
    data = read_json(root, ATTRACTION_RULES)
    default_days = data.get('review_days', 30)
    if not isinstance(default_days, int) or isinstance(default_days, bool) or default_days <= 0:
        raise DataError(f'{ATTRACTION_RULES}: review_days must be a positive integer')
    rules = data.get('rules')
    if not isinstance(rules, list):
        raise DataError(f'{ATTRACTION_RULES}: expected a rules array')
    items = []
    for index, rule in enumerate(rules):
        where = f'{ATTRACTION_RULES} rule {index}'
        if not isinstance(rule, dict) or not isinstance(rule.get('id'), str):
            raise DataError(f'{where}: no id')
        checked = day(rule.get('checked_on'), where)
        period = rule.get('review_days', default_days)
        if not isinstance(period, int) or isinstance(period, bool) or period <= 0:
            raise DataError(f'{where}: review_days must be a positive integer')
        due = (checked + timedelta(days=period)).isoformat()
        items.append(Item(ATTRACTION_RULES, rule['id'], 'review', due, period))
    return items


def authorization_deadline_items(root):
    """Collect authorization expiry deadlines (e.g. hk_demo, oss_backup, mac_provider_acceptance) when present."""
    if not (root / AUTHORIZATION_DEADLINES).exists():
        return []
    data = read_json(root, AUTHORIZATION_DEADLINES)
    deadlines = data.get('deadlines') if isinstance(data, dict) else None
    if not isinstance(deadlines, dict) or not deadlines:
        raise DataError(f'{AUTHORIZATION_DEADLINES}: expected non-empty deadlines object')
    items = []
    for name, raw in sorted(deadlines.items()):
        where = f'{AUTHORIZATION_DEADLINES} deadline {name}'
        if not isinstance(raw, str):
            raise DataError(f'{where}: ISO timestamp string required, got {raw!r}')
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise DataError(f'{where}: {exc}') from exc
        if dt.tzinfo is None:
            raise DataError(f'{where}: explicit timezone offset required')
        due_day = dt.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()
        # Authorization deadlines always get the full warning lead (14 days minimum).
        items.append(Item(AUTHORIZATION_DEADLINES, f'authorization.{name}', 'authorization', due_day, 2 * WINDOW_DAYS))
    return items


def collect(root=ROOT, *, scope='all'):
    if scope == 'authorization':
        return authorization_deadline_items(root)
    knowledge = (
        visitor_items(root)
        + arrival_items(root)
        + entry_file_items(root, BUSINESS_RULES)
        + entry_file_items(root, TRAVEL_RULES)
        + attraction_items(root)
    )
    if scope == 'knowledge':
        return knowledge
    return knowledge + authorization_deadline_items(root)


def lead_days(item, window=WINDOW_DAYS):
    """Days before the due day the warning starts: the window, or half the item's period if shorter."""
    return max(1, min(window, item.period // 2))


def classify(items, *, as_of, window=WINDOW_DAYS):
    """(expired, due soon): due on or before as_of, and due within the item's lead time."""
    expired = sorted((i for i in items if i.due <= as_of.isoformat()), key=lambda i: (i.due, i.path, i.id))
    soon = sorted((i for i in items
                   if as_of.isoformat() < i.due <= (as_of + timedelta(days=lead_days(i, window))).isoformat()),
                  key=lambda i: (i.due, i.path, i.id))
    return expired, soon


def classify_with_deferred(items, *, as_of, window=WINDOW_DAYS, deferred_ids=DEFERRED_NATURAL_EXPIRIES):
    """(expired, due soon, deferred): split JT-approved deferred natural expiries from actionable expiries."""
    deferred_map = deferred_ids or {}
    raw_expired, raw_soon = classify(items, as_of=as_of, window=window)
    expired = [i for i in raw_expired if i.id not in deferred_map]
    deferred = [i for i in raw_expired if i.id in deferred_map]
    soon = [i for i in raw_soon if i.id not in deferred_map]
    return expired, soon, deferred


LABEL = {'expires': '条目到期', 'review': '复核到期', 'policy_end': '政策截止', 'authorization': '授权到期'}


def escape(text):
    return text.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def annotations(expired, soon, *, as_of, deferred=()):
    lines = []
    for item in expired:
        lines.append(f'::error file={item.path},title=事实数据已过期（{LABEL[item.kind]}）::'
                     + escape(f'{item.id} 自 {item.due} 起已过期，请对照来源复核后更新日期（不挡合并）'))
    for item in deferred:
        reason = DEFERRED_NATURAL_EXPIRIES.get(item.id, '已核准暂缓续期')
        lines.append(f'::warning file={item.path},title=事实数据自然过期已核准暂缓（{LABEL[item.kind]}）::'
                     + escape(f'{item.id} 自 {item.due} 起自然过期（{reason}）'))
    for item in soon:
        left = (date.fromisoformat(item.due) - as_of).days
        lines.append(f'::warning file={item.path},title=事实数据将到期（{LABEL[item.kind]}）::'
                     + escape(f'{item.id} 将于 {item.due} 过期，还剩 {left} 天，请提前复核'))
    return lines


def summary(expired, soon, *, as_of, window, deferred=()):
    rows = [f'### 事实数据到期预警（{as_of.isoformat()}，提前 {window} 天）', '',
            f'已过期 {len(expired)} 项，已核准自然过期暂缓 {len(deferred)} 项，进入预警期 {len(soon)} 项（提前 {window} 天与复核周期一半取较短者）。', '']
    if expired or deferred or soon:
        rows += ['| 状态 | 失效日 | 类型 | 条目 | 文件 |', '|---|---|---|---|---|']
        rows += [f'| 已过期 | {i.due} | {LABEL[i.kind]} | `{i.id}` | `{i.path}` |' for i in expired]
        rows += [f'| 自然过期（暂缓） | {i.due} | {LABEL[i.kind]} | `{i.id}` | `{i.path}` |' for i in deferred]
        rows += [f'| 将到期 | {i.due} | {LABEL[i.kind]} | `{i.id}` | `{i.path}` |' for i in soon]
    return '\n'.join(rows) + '\n'


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--as-of', help='test clock YYYY-MM-DD; default is today in Asia/Shanghai')
    parser.add_argument('--window', type=int, default=WINDOW_DAYS, help='longest warning lead in days')
    parser.add_argument('--scope', choices=('all', 'authorization', 'knowledge'), default='all',
                        help='subset to inspect/gate (default: all)')
    parser.add_argument('--json', action='store_true', help='print the lists as JSON instead of annotations')
    parser.add_argument('--strict', action='store_true', help='exit non-zero (2) when any non-deferred expired item is present')
    parser.add_argument('--fail-within-days', type=int, default=None,
                        help='CI/ops gate: exit non-zero (2) when any non-deferred item is expired or due within N days')
    args = parser.parse_args(argv)
    if args.fail_within_days is not None and args.fail_within_days < 0:
        print('::error title=事实数据到期检查参数错误::--fail-within-days must be >= 0')
        return 1
    try:
        as_of = day(args.as_of, '--as-of') if args.as_of else datetime.now(ZoneInfo('Asia/Shanghai')).date()
        all_items = collect(root, scope=args.scope)
        expired, soon, deferred = classify_with_deferred(all_items, as_of=as_of, window=args.window)
    except DataError as exc:
        print(f'::error title=事实数据到期检查读不了数据::{escape(str(exc))}')
        return 1
    gate_hits = []
    if args.fail_within_days is not None:
        cutoff = (as_of + timedelta(days=args.fail_within_days)).isoformat()
        gate_hits = sorted(
            (i for i in all_items if i.due <= cutoff and i.id not in DEFERRED_NATURAL_EXPIRIES),
            key=lambda i: (i.due, i.path, i.id),
        )
    should_fail = bool((args.strict and expired) or (args.fail_within_days is not None and gate_hits))
    if args.json:
        payload = {
            'as_of': as_of.isoformat(),
            'scope': args.scope,
            'window_days': args.window,
            'expired': [asdict(i) for i in expired],
            'deferred_natural_expiries': [
                {**asdict(i), 'reason': DEFERRED_NATURAL_EXPIRIES[i.id]} for i in deferred
            ],
            'due_soon': [asdict(i) for i in soon],
        }
        if args.fail_within_days is not None:
            payload['fail_within_days'] = args.fail_within_days
            payload['gate_hits'] = [asdict(i) for i in gate_hits]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2 if should_fail else 0
    for line in annotations(expired, soon, as_of=as_of, deferred=deferred):
        print(line)
    print(f'fact expiry: {len(expired)} expired, {len(deferred)} deferred natural, {len(soon)} in their warning lead (at most {args.window} days; as of {as_of})')
    target = os.environ.get('GITHUB_STEP_SUMMARY')
    if target:
        with open(target, 'a', encoding='utf-8') as handle:
            handle.write(summary(expired, soon, as_of=as_of, window=args.window, deferred=deferred))
    return 2 if should_fail else 0


if __name__ == '__main__':
    sys.exit(main())
