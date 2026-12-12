"""#2650: CJ_LIO_NO_TRAILING_QUESTION swaps the flat closing rule; off, the prompt is byte for byte as before."""
import os
import unittest
from unittest.mock import patch

from cj_message import lio_prompt
from cj_message.lio_prompt import NO_TRAILING, render

SWITCH = 'CJ_LIO_NO_TRAILING_QUESTION'
OLD = 'End with at most one specific question'


def rendered(env, **options):
    with patch.dict(os.environ, env):
        for name in (SWITCH, 'CJ_LIO_PROMPT_V2'):
            if name not in env:
                os.environ.pop(name, None)
        return render('en', **options)


class NoTrailingQuestion(unittest.TestCase):
    def test_off_unless_exactly_one(self):
        for v2 in ('0', '1'):
            base = rendered({'CJ_LIO_PROMPT_V2': v2}, detailed=True)
            for value in ('0', 'on', ''):
                self.assertEqual(rendered({'CJ_LIO_PROMPT_V2': v2, SWITCH: value}, detailed=True), base)
            self.assertIn(OLD, base)
            self.assertNotIn(NO_TRAILING, base)

    def test_on_replaces_only_the_closing_rule_on_flat_answers(self):
        for v2, detailed in (('0', False), ('0', True), ('1', True)):
            off = rendered({'CJ_LIO_PROMPT_V2': v2}, detailed=detailed)
            on = rendered({'CJ_LIO_PROMPT_V2': v2, SWITCH: '1'}, detailed=detailed)
            closing = (lio_prompt.V2_PARAGRAPHS[lio_prompt._V2_CLOSING] if v2 == '1' and detailed
                       else lio_prompt.CLOSING['flat'])
            self.assertEqual(off.count(closing), 1)
            self.assertEqual(on, off.replace(closing, NO_TRAILING))

    def test_one_screen_is_unchanged(self):
        self.assertEqual(rendered({SWITCH: '1'}, layout='one-screen'), rendered({}, layout='one-screen'))


if __name__ == '__main__':
    unittest.main()
