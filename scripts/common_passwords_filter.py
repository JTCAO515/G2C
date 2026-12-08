"""Build backend/auth/cj_auth/common_passwords.txt from a ranked password list (ADR-0013 section 4, #2540).

Reads the list as data only. Keeps, in the list's own rank order, the first LIMIT entries that after NFKC are 8..128
code points, contain no control character (Unicode Cc), have no leading/trailing whitespace and do not start with
"#" (the loader treats such lines as comments); entries are lower-cased and duplicates (after NFKC and lower-casing)
dropped. Lines that are not UTF-8 are skipped.

    python3 -I scripts/common_passwords_filter.py <ranked list> <output> --source <url> --commit <sha> --blob <sha>
"""
import argparse
from pathlib import Path
import unicodedata

LIMIT = 10000
MIN, MAX = 8, 128


def entries(raw, limit=LIMIT):
    seen, kept = set(), []
    for line in raw.split(b'\n'):
        try:
            text = line.rstrip(b'\r').decode('utf-8')
        except UnicodeDecodeError:
            continue
        value = unicodedata.normalize('NFKC', text)
        if (not MIN <= len(value) <= MAX or value != value.strip() or value.startswith('#')
                or any(unicodedata.category(c) == 'Cc' for c in value)):
            continue
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        kept.append(key)
        if len(kept) == limit:
            break
    return kept


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source_file', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--source', required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--blob', required=True)
    args = parser.parse_args()
    kept = entries(args.source_file.read_bytes())
    if len(kept) != LIMIT:
        raise SystemExit(f'only {len(kept)} entries')
    header = [
        '# Common-password list for password-setup (ADR-0013 section 4, ACCOUNT-SIGNIN@1.1). One entry per line, compared',
        '# case-insensitively after NFKC; lines starting with # are comments.',
        f'# source: {args.source}',
        f'# SecLists commit {args.commit}, file blob {args.blob} (the file was removed from SecLists master on',
        '# 2025-05-08 as a duplicate wordlist; this is its last version). Download approved by JT 2026-12-08.',
        f'# Filter: scripts/common_passwords_filter.py: first {LIMIT} by rank that after NFKC are {MIN}-{MAX} code points,',
        '# without control characters, edge whitespace or a leading #; lower-cased, duplicates dropped.',
        '# SecLists license (MIT): Copyright (c) 2018 Daniel Miessler. Permission is hereby granted, free of charge, to any',
        '# person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the',
        '# Software without restriction, including without limitation the rights to use, copy, modify, merge, publish,',
        '# distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is',
        '# furnished to do so, subject to the following conditions: The above copyright notice and this permission notice',
        '# shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS",',
        '# WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF',
        '# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR',
        '# COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT',
        '# OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE',
        '# SOFTWARE.',
    ]
    args.output.write_text('\n'.join(header + kept) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
