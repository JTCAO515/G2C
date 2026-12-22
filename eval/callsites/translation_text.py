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

from cj_api.translation import ALL_LANGUAGES

from .core import Score

CASES = Path(__file__).with_name('translation_text_cases.v1.json')
I18N_CASES = Path(__file__).with_name('translation_text_i18n_cases.v1.json')
MAX_TOKENS = 2048
HAN = re.compile(r'[\u4e00-\u9fff]')
LATIN = re.compile(r'[A-Za-z]')
LATIN_LETTER = re.compile(r'[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f]')
KANA = re.compile(r'[\u3040-\u309f\u30a0-\u30ff\u31f0-\u31ff]')
CYRILLIC = re.compile(r'[\u0400-\u04ff]')
HANGUL = re.compile(r'[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]')
NUMBER = r'[\d零〇一二两三四五六七八九十百千万亿]'


def _in_target_script(target, text):
    han = len(HAN.findall(text))
    latin = len(LATIN.findall(text))
    latin_letter = len(LATIN_LETTER.findall(text))
    kana = len(KANA.findall(text))
    cyrillic = len(CYRILLIC.findall(text))
    hangul = len(HANGUL.findall(text))
    if target == 'zh':
        return han > 0 and han * 2 >= latin_letter and kana == 0 and cyrillic == 0 and hangul == 0
    if target == 'en':
        return latin > 0 and han <= latin // 10 and kana == 0 and cyrillic == 0 and hangul == 0
    if target in ('fr', 'es'):
        # Allow concise preserved Chinese street/station names alongside French/Spanish text.
        return latin_letter > 0 and han * 3 <= latin_letter and kana == 0 and cyrillic == 0 and hangul == 0
    if target == 'ja':
        # Allow short Latin terms (e.g. T2, Wi-Fi) while rejecting mostly English text with stray kana.
        return kana > 0 and kana * 2 >= latin_letter and cyrillic == 0 and hangul == 0
    if target == 'ru':
        return cyrillic > 0 and han * 3 <= cyrillic and kana == 0 and hangul == 0
    if target == 'ko':
        return hangul > 0 and han <= hangul and kana == 0 and cyrillic == 0
    return False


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
            if (case['source'] not in ALL_LANGUAGES or case['target'] not in ALL_LANGUAGES
                    or case['source'] == case['target'] or not case['must']):
                raise ValueError(f"{case['id']}: distinct supported languages required, with at least one must group")
        return cases

    def request(self, case):
        source, target = ALL_LANGUAGES[case['source']], ALL_LANGUAGES[case['target']]
        return dict(system=f'Translate the user message from {source} to {target}. Output only the translation.',
                    messages=[dict(role='user', content=case['text'])], max_tokens=MAX_TOKENS,
                    translation_options=dict(source_lang=source, target_lang=target))

    def failed_extra(self, case):
        return {}

    def score(self, case, text):
        out = text.strip()
        in_target = _in_target_script(case['target'], out)
        if not in_target or out == case['text'].strip():
            return Score(False, False, 'not in the target language')
        low = unicodedata.normalize('NFKC', out).lower().replace('’', "'")
        missing = [group[0] for group in case['must'] if not any(_contains(low, option) for option in group)]
        banned = [word for word in case.get('never', ()) if word.lower() in low]
        detail = '; '.join(filter(None, ['missing ' + ', '.join(missing) if missing else '',
                                         'contains ' + ', '.join(banned) if banned else '']))
        return Score(True, not missing and not banned, detail)
