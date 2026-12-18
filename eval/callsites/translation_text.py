"""Call point 18, text only (#2650, from #1763): the translation plugin's text call.

The qwen-mt-flash request is the product's (cj_api.translation: one user message, translation_options with the
product's language names, max_tokens 2048), except that the runner streams it and the product does not. General-model candidates (text output) get a one-line instruction instead,
since they take no translation_options. `format_ok`: the output is in the target script and is not the source echoed
back. `correct`: additionally every `must` group has one of its alternatives in the output (case-insensitive) and no
`never` string appears: numbers, names, negations and allergens, the things that hurt a traveler when lost. It is a
floor, not a fluency score. Speech, image and TTS are not covered. Nothing is sent without --real.
"""
import json
from pathlib import Path
import re
import unicodedata

from cj_api.translation import LANGUAGES

from .core import Score

CASES = Path(__file__).with_name('translation_text_cases.v1.json')
MAX_TOKENS = 2048
HAN = re.compile(r'[\u4e00-\u9fff]')
LATIN = re.compile(r'[A-Za-z]')
NUMBER = r'[\d零〇一二两三四五六七八九十百千万亿]'


def _contains(text, option):
    # A complete quantity or identifier, not 120 inside 1200 or 六 inside 十六.
    token = re.escape(option.lower())
    if re.match(NUMBER, option):
        token = rf'(?<!{NUMBER})(?<!{NUMBER}[.,点])' + token
    if re.match(NUMBER, option[-1]):
        token += rf'(?!{NUMBER})(?![.,点]{NUMBER})'
    return re.search(token, text) is not None


class TranslationText:
    name = 'translation.1:text'

    def cases(self, path=CASES):
        cases = json.loads(Path(path).read_text(encoding='utf-8'))['cases']
        if len({case['id'] for case in cases}) != len(cases):
            raise ValueError('duplicate case id')
        for case in cases:
            if {case['source'], case['target']} != set(LANGUAGES) or not case['must']:
                raise ValueError(f"{case['id']}: zh to en or en to zh, with at least one must group")
        return cases

    def request(self, case):
        source, target = LANGUAGES[case['source']], LANGUAGES[case['target']]
        return dict(system=f'Translate the user message from {source} to {target}. Output only the translation.',
                    messages=[dict(role='user', content=case['text'])], max_tokens=MAX_TOKENS,
                    translation_options=dict(source_lang=source, target_lang=target))

    def failed_extra(self, case):
        return {}

    def score(self, case, text):
        out = text.strip()
        han, latin = len(HAN.findall(out)), len(LATIN.findall(out))
        in_target = han > 0 if case['target'] == 'zh' else latin > 0 and han <= latin // 10
        if not in_target or out == case['text'].strip():
            return Score(False, False, 'not in the target language')
        low = unicodedata.normalize('NFKC', out).lower().replace('’', "'")
        missing = [group[0] for group in case['must'] if not any(_contains(low, option) for option in group)]
        banned = [word for word in case.get('never', ()) if word.lower() in low]
        detail = '; '.join(filter(None, ['missing ' + ', '.join(missing) if missing else '',
                                         'contains ' + ', '.join(banned) if banned else '']))
        return Score(True, not missing and not banned, detail)
