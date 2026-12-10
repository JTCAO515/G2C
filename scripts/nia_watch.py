"""Read the National Immigration Administration's notice and policy-explanation lists once a day and name what is new
(F-8, #2740): a new notice may change an entry card (visa-free lists, transit, arrival card) before its review day.

Reads two public list pages of www.nia.gov.cn (通知公告 n741542, 政策解读 n741577), first page only: the 2026 items all
fit there. Every item not in knowledge/watch/nia-seen.v1.json is printed as a GitHub ::warning annotation and, when
GITHUB_STEP_SUMMARY is set, as a table in the job summary. Whoever owns the entry cards reads it, re-checks the cards it
touches (knowledge/arrival, docs/design/fact-card.md), and adds the item to the seen list in that pull request.

Read only, no key, no write anywhere but the job summary. It never fails the run: a page that cannot be read or parsed
is a ::notice and the exit code stays 0 (GitHub's machines may not reach the site). Exit 1 only when the seen list
itself is broken, as every item would then look new.

Usage: python3 -B scripts/nia_watch.py [--seen PATH] [--json]
"""
import argparse
import html
import json
import os
from pathlib import Path
import re
import sys
import urllib.request
import zlib

ROOT = Path(__file__).resolve().parents[1]
SEEN = ROOT / 'knowledge/watch/nia-seen.v1.json'
BASE = 'https://www.nia.gov.cn/n741440/'
COLUMNS = {'n741542': '通知公告', 'n741577': '政策解读'}
TIMEOUT_SECONDS = 20
MAX_BYTES = 2 * 1024 * 1024
_ITEM = re.compile(r'<a href="[^"]*?/n741440/(n741\d{3})/(c\d{4,12})/content\.html"[^>]*>([^<]{1,300})</a>\s*'
                   r'<span[^>]*>(\d{4}-\d{2}-\d{2})</span>')


class SeenError(Exception):
    pass


def parse(page):
    """[(column, item id, title, date)] in page order, from the HTML of one list page."""
    # Whitespace, line breaks included, folds to one space: a title printed after ::warning:: can never start a line
    # of its own, which the runner would read as a workflow command.
    return [(column, item, ' '.join(html.unescape(title).split()), day) for column, item, title, day in _ITEM.findall(page)]


def decode(raw):
    # The site sends gzip whether or not it was asked for. At most MAX_BYTES come out, however small the input.
    if raw[:2] == b'\x1f\x8b':
        raw = zlib.decompressobj(31).decompress(raw, MAX_BYTES)
    return raw.decode('utf-8', 'replace')


def fetch(column, opener=None):
    request = urllib.request.Request(BASE + column + '/index.html', headers={'User-Agent': 'Mozilla/5.0 (G2C fact watch)'})
    with (opener or urllib.request.urlopen)(request, timeout=TIMEOUT_SECONDS) as response:
        return decode(response.read(MAX_BYTES + 1)[:MAX_BYTES])


def load_seen(path=SEEN):
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise SeenError(f'{path}: {error}') from error
    if type(doc) is not dict or doc.get('version') != 'g2c-nia-seen.1' or type(doc.get('items')) is not list:
        raise SeenError(f'{path}: version g2c-nia-seen.1 with a list of items required')
    seen = set()
    for item in doc['items']:
        if (type(item) is not dict or item.keys() != {'id', 'column', 'title', 'date'} or item['column'] not in COLUMNS
                or not re.fullmatch(r'c\d{4,12}', str(item['id'])) or item['id'] in seen):
            raise SeenError(f'{path}: bad or repeated item {item!r}')
        seen.add(item['id'])
    return seen


def main(argv=None, *, fetcher=fetch, environ=os.environ):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--seen', default=str(SEEN))
    parser.add_argument('--json', action='store_true')
    options = parser.parse_args(argv)
    try:
        seen = load_seen(options.seen)
    except SeenError as error:
        print(f'::error::{error}')
        return 1
    new, unread = [], []
    for column, name in COLUMNS.items():
        try:
            items = parse(fetcher(column))
        except Exception as error:  # the site, the network or the page: logged, never a red run
            unread.append(column)
            print(f'::notice::NIA {name} list not read: {type(error).__name__}')
            continue
        if not items:
            unread.append(column)
            print(f'::notice::NIA {name} list read but no item recognised; the page layout may have changed')
            continue
        new += [dict(column=column, id=item, title=title, date=day) for col, item, title, day in items
                if col == column and item not in seen]
    if options.json:
        print(json.dumps(dict(new=new, unread=unread), ensure_ascii=False, indent=1))
    for item in new:
        url = f"{BASE}{item['column']}/{item['id']}/content.html"
        print(f"::warning::NIA {COLUMNS[item['column']]} {item['date']} new: {item['title']} {url}")
    summary = environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as out:
            out.write(f'## NIA notices: {len(new)} new, {len(unread)} list(s) not read\n\n')
            if new:
                out.write('| column | date | title | id |\n|---|---|---|---|\n')
                for item in new:
                    out.write(f"| {COLUMNS[item['column']]} | {item['date']} | {item['title']} | {item['id']} |\n")
    print(f'NIA watch: {len(new)} new item(s); {len(unread)} list(s) not read')
    return 0


if __name__ == '__main__':
    sys.exit(main())
