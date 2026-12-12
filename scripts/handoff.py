#!/usr/bin/env python3
"""Render or check HANDOFF.md, or read a short lane snapshot from docs/handoff.json."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render(data):
    def cell(value):
        return str(value).replace('|', r'\|').replace('\n', '<br>')

    lines = [
        '# Project Handoff', '',
        '> Generated from `docs/handoff.json`; edit the JSON, not this file.',
        '> Run `python3 -B scripts/handoff.py render`, then `python3 -B scripts/handoff.py check`.',
        '> Repository files, Git, Issue and CI state remain authoritative.', '',
        '## Five-Minute Takeover', '',
        '1. Run `git fetch origin` and `git status --short --branch`; preserve unrelated work.',
        '2. Read the mandatory files below in order.',
        '3. Check open PRs and their exact-head CI before extending the current slice.',
        '4. Execute only the next action; keep external-resource authorization separate.',
        '5. Update the JSON and render this file before stopping.', '',
        '## Snapshot', '', '| Field | Current value |', '| --- | --- |',
    ]
    for label, key in [('Objective', 'objective'), ('Status', 'status'), ('Phase', 'currentPhase'),
                       ('Accepted Issue', 'acceptedIssue'), ('Owner', 'owner'),
                       ('Last updated', 'lastUpdated')]:
        lines.append(f'| {label} | {cell(data[key])} |')
    for heading, key in [('Active Work', 'activeWork'), ('Accepted Assumptions', 'assumptions'),
                         ('Frozen Decisions', 'decisions'), ('Architecture Contracts', 'architectureContracts')]:
        lines += ['', f'## {heading}', ''] + [f'- {v}' for v in data[key]]
    lines += ['', '## Changed Files', '', '| Path | Reason |', '| --- | --- |']
    lines += [f'| `{cell(v["path"])}` | {cell(v["reason"])} |' for v in data['changedFiles']]
    lines += ['', '## Verification Evidence', '', '| Status | Command | Result | Artifact |', '| --- | --- | --- | --- |']
    for v in data['verification']:
        lines.append(f'| {cell(v["status"])} | `{cell(v["command"])}` | {cell(v["summary"])} | {cell(v["artifact"] or "—")} |')
    for heading, key in [('Blockers', 'blockers'), ('Risks', 'risks'), ('Operator Actions', 'operatorActions')]:
        lines += ['', f'## {heading}', ''] + ([f'- {v}' for v in data[key]] or ['None recorded.'])
    action = data['nextAction']
    lines += ['', '## Next Smallest Action', '', f'- Action: {action["description"]}',
              f'- Expected observation: {action["expectedObservation"]}',
              f'- Resume command: `{action["command"]}`', '', '## Rollback', '', data['rollback'],
              '', '## Mandatory Reading Order', '']
    lines += [f'{i}. [{p}]({p})' for i, p in enumerate(data['mandatoryReadingOrder'], 1)]
    lines += ['', '## Integrity Check', '', '```bash', 'python3 -B scripts/handoff.py check', '```', '']
    return '\n'.join(lines)


# Only explicit headings identify a lane. Mentions, archived paragraphs and
# previousState can refer to other owners or superseded instructions.
LANE = re.compile(r'(?:Lane |\[\d+ 版 · )([A-Z][A-Z0-9]*)(?=\s|[:：（\u4e00-\u9fff]|$)')


def brief(data, lane):
    entries = {}
    for key, texts in [('acceptedIssue', data['acceptedIssue'].split('\n\n')),
                       ('activeWork', data['activeWork']), ('blockers', data['blockers']),
                       ('nextAction/description', data['nextAction']['description'].split('\n\n'))]:
        for index, text in enumerate(texts):
            match = LANE.match(text)
            if match:
                name = match.group(1)
                entries.setdefault(name, {}).setdefault(key, []).append((index, text))

    keys = ', '.join(sorted(entries)) or '无'
    lines = [f'docs/handoff.json 历史快照 · lastUpdated {data["lastUpdated"]}',
             '续作前核对最新指派、origin/main、Issue、开放 PR、精确 head CI、文件锁和冻结状态。快照不授予权限。']
    if lane is None:
        return '\n'.join(lines + [f'可用历史线键（brief --lane KEY） {keys}'])
    if lane not in entries:
        raise SystemExit(f'unknown lane {lane!r} (available: {keys})')

    lines.append(f'Lane {lane} · 按源顺序摘录各字段首条，非时间排序。未列出不代表已完成或无阻塞。')
    for key, records in entries[lane].items():
        index, text = records[0]
        location = f'#/{key}'
        array = key in ('activeWork', 'blockers')
        location += f'/{index}' if array else f' 第 {index + 1} 段'
        if len(records) > 1:
            other = ', '.join(str(i if array else i + 1) for i, _ in records[1:9])
            location += f'（另见{"下标" if array else "段号"} {other}{"…" if len(records) > 9 else ""}）'
        # One array entry can include archived paragraphs after its lane heading.
        if array:
            text = ' '.join(part for part in re.split(r'\r?\n[ \t]*\r?\n', text)
                            if not re.match(r'\s*\[历史[^\]\n]*\]', part))
        excerpt = ' '.join(text.split())
        if len(excerpt) > 180:
            excerpt = excerpt[:180] + '…'
        lines.append(f'{location} {excerpt}')
    if 'nextAction/description' not in entries[lane]:
        lines.append('#/nextAction/description 未列此线专属下一步，请以最新 Issue 和指派为准。')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('render')
    commands.add_parser('check')
    summary = commands.add_parser('brief', help='List historical lane keys or show one lane', allow_abbrev=False)
    summary.add_argument('--lane', metavar='KEY', help='Exact lane key from the snapshot')
    args = parser.parse_args()
    data = json.loads((ROOT / 'docs/handoff.json').read_text(encoding='utf-8'))
    if data['readingOrder'] != data['mandatoryReadingOrder']:
        raise SystemExit('handoff reading orders differ')
    for path in data['mandatoryReadingOrder']:
        if not (ROOT / path).is_file():
            raise SystemExit(f'missing mandatory reading: {path}')
    if args.command == 'brief':
        print(brief(data, args.lane))
        return
    content = render(data)
    target = ROOT / 'HANDOFF.md'
    if args.command == 'render':
        target.write_text(content, encoding='utf-8', newline='\n')
        print('HANDOFF.md rendered')
    elif target.read_text(encoding='utf-8') != content:
        raise SystemExit('HANDOFF.md is stale; run python3 -B scripts/handoff.py render')
    else:
        print('HANDOFF.md matches docs/handoff.json; mandatory reading exists')


if __name__ == '__main__':
    main()
