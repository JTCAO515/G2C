"""scripts/nia_watch.py: the daily read of the NIA notice lists (#2740), offline."""
from contextlib import redirect_stdout
import gzip
import io
import json
import unittest

from scripts import nia_watch

PAGE = '''<div class="list_bd"><ul>
<li>
<a href="../../n741440/n741542/c1830815/content.html" target="_blank" style="width: 680px;">关于恢复签发&ldquo;通行证&rdquo;的公告</a>
<span style="width:120px;">2026-12-09</span>
</li>
<li>
<a href="../../n741440/n741542/c1999999/content.html" target="_blank">新公告</a>
<span>2026-12-11</span>
</li>
<li><a href="https://www.nia.gov.cn/n1400018/c1400297/content.html" class="icon1"></a></li>
</ul></div>'''
SEEN = dict(version='g2c-nia-seen.1', items=[dict(id='c1830815', column='n741542', title='x', date='2026-12-09')])


class Watch(unittest.TestCase):

    def run_with(self, pages, seen=SEEN, environ=None):
        import os
        import tempfile
        path = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            seen_path = os.path.join(folder, 'seen.json')
            with open(seen_path, 'w', encoding='utf-8') as out:
                out.write(json.dumps(seen) if isinstance(seen, dict) else seen)
            env = dict(environ or {})
            if 'summary' in env:
                env['GITHUB_STEP_SUMMARY'] = os.path.join(folder, 'summary.md')
            def fetcher(column):
                page = pages.get(column)
                if isinstance(page, Exception):
                    raise page
                return page or ''
            with redirect_stdout(path):
                code = nia_watch.main(['--seen', seen_path], fetcher=fetcher, environ=env)
            summary = open(env['GITHUB_STEP_SUMMARY'], encoding='utf-8').read() if 'summary' in env else ''
        return code, path.getvalue(), summary

    def test_parse_reads_items_and_dates_and_skips_other_links(self):
        self.assertEqual(nia_watch.parse(PAGE), [('n741542', 'c1830815', '关于恢复签发“通行证”的公告', '2026-12-09'),
                                                 ('n741542', 'c1999999', '新公告', '2026-12-11')])

    def test_a_title_can_never_start_a_line_of_its_own(self):
        page = PAGE.replace('新公告', 'x&#10;::error::forged\n  y')
        title = nia_watch.parse(page)[1][2]
        self.assertEqual(title, 'x ::error::forged y')
        code, out, _ = self.run_with({'n741542': page})
        self.assertFalse(any(line.startswith('::error::') for line in out.splitlines()))

    def test_decompression_is_bounded(self):
        bomb = gzip.compress(b'a' * (nia_watch.MAX_BYTES * 4))
        self.assertEqual(len(nia_watch.decode(bomb)), nia_watch.MAX_BYTES)

    def test_gzip_is_read_whether_asked_for_or_not(self):
        self.assertEqual(nia_watch.decode(gzip.compress(PAGE.encode())), PAGE)
        self.assertEqual(nia_watch.decode(PAGE.encode()), PAGE)

    def test_only_unseen_items_are_named_and_the_run_stays_green(self):
        code, out, summary = self.run_with({'n741542': PAGE, 'n741577': PAGE}, environ={'summary': 1})
        self.assertEqual(code, 0)
        warnings = [line for line in out.splitlines() if line.startswith('::warning::')]
        self.assertEqual(len(warnings), 1)
        self.assertIn('2026-12-11 new: 新公告 https://www.nia.gov.cn/n741440/n741542/c1999999/content.html', warnings[0])
        self.assertIn('| 通知公告 | 2026-12-11 | 新公告 | c1999999 |', summary)

    def test_an_unreadable_or_changed_page_is_a_notice_not_a_failure(self):
        code, out, _ = self.run_with({'n741542': OSError('blocked'), 'n741577': '<html>new layout</html>'})
        self.assertEqual(code, 0)
        self.assertIn('::notice::NIA 通知公告 list not read: OSError', out)
        self.assertIn('::notice::NIA 政策解读 list read but no item recognised', out)
        self.assertNotIn('::warning::', out)

    def test_a_broken_seen_list_fails_as_every_item_would_look_new(self):
        for seen in ('not json', dict(version='x', items=[]),
                     dict(SEEN, items=SEEN['items'] * 2), dict(SEEN, items=[dict(SEEN['items'][0], column='n1')])):
            with self.subTest(seen=seen):
                self.assertEqual(self.run_with({'n741542': PAGE}, seen=seen)[0], 1)

    def test_the_repository_seen_list_is_valid(self):
        seen = nia_watch.load_seen()
        self.assertGreater(len(seen), 20)
        self.assertIn('c1796294', seen)      # the 2026-08-20 transit and Hainan notice


if __name__ == '__main__':
    unittest.main()
