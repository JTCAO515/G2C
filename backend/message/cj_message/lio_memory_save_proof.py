"""#2626 Part 2 (CJ_LIO_MEMORY_SAVE_PROOF, off by default): a passive "X is saved" sentence needs a saved item of the same RUN.

"Your museum preference is now saved." is false while the preference is only a suggestion and true after the traveler
taps Remember, so the words alone cannot decide it, and neither can the current memory state (a later tap would change
how an old answer reads). The worker therefore decides once, when the answer is finished, against the saved items that
this RUN's answer was really given, and commits the verdict as an effect: the positions of the sentences that no given
item supports. It holds numbers only, no text of the answer or of any item. The API replaces those sentences when it
shows the answer; a RUN without the effect is shown as before.

Deliberately narrow: only an affirmative statement that names a preference or memory as saved; questions, negations and
"after you tap" wording are not claims. Words that cannot be compared (the sentence in one script, every saved item in
the other) are left alone.
"""
import logging
import os
import re

EFFECT = 'lio_memory_save_unproved.1:'
_MAX = 32
_MAX_SENTENCE = 400   # a longer sentence is not judged; with whitespace runs folded, every pattern stays linear

_DONE_EN = r"(?:saved|added|stored|recorded)"
_PLACE_EN = r"(?:your\s+)?(?:saved\s+)?(?:preferences|memory|memories)\b"
_BE_EN = r"\b(?:is|are|has\s+been|have\s+been|was|were)\s+(?:now\s+|already\s+|just\s+)*"
_EN = (
    re.compile(r"\byour\s+(?P<what>[^.,;:!?\n]{0,48}?)\s*\bpreferences?\s*" + _BE_EN + _DONE_EN + r"\b", re.I),
    re.compile(r"^(?P<what>[^.,;:!?\n]{0,64}?)" + _BE_EN + _DONE_EN + r"\s+(?:to|in|into|on|among)\s+" + _PLACE_EN, re.I),
    re.compile(r"^(?P<what>[^.,;:!?\n]{0,64}?)\b(?:is|are)\s+now\s+(?:on|in|among)\s+your\s+" + _PLACE_EN, re.I),
)
_VERB_ZH = r'(?:添加|保存|记录|存|记|加)'
_PLACE_ZH = r'(?:你的)?[^。！？，,；;：:\n]{0,4}?(?:偏好|记忆)'
_ZH = (
    re.compile(r'(?:已经|已)(?:将|把)(?P<what>[^。！？，,；;：:\n]{1,24}?)' + _VERB_ZH + r'(?:到|进|入|在)了?' + _PLACE_ZH),
    re.compile(r'^(?P<what>[^。！？，,；;：:\n]{1,24}?)(?:现在)?(?:已经|已)(?:被)?' + _VERB_ZH + r'(?:到|进|入|在)了?' + _PLACE_ZH),
    re.compile(r'(?P<what>[^。！？，,；;：:\n]{0,16}?)偏好(?:现在)?(?:已经|已)(?:被)?(?:保存|存好|存下|记下|记录|添加)'),
)
_OPEN_EN = re.compile(r"\b(?:not|no|nothing|never|none|neither|if|once|after|until|when|unless|whether|can't|cannot|won't|would|will)\b|n't\b|\?", re.I)
_OPEN_ZH = re.compile(r'没|未|不|如果|一旦|之后|以后|后才|才会|才能|要是|是否|吗|[？?]')
_STOP_EN = frozenset('''a an the this that these those it its your you i my me for of to in on at and or with as by from
    preference preferences memory memories profile saved like likes liking love loves prefer prefers travel trip new now
    already just also both is are was were has have been'''.split())
_STOP_ZH = frozenset('喜欢 欢的 偏好 你的 这个 这条 这项 一个 一条 爱好 旅行 出行 已经 现在 关于 对于 保存 记忆'.split())
_SENTENCE_END = re.compile(r'(?<=[。！？!?\n])|(?<=\.)(?=\s)')
_HAN = re.compile(r'[㐀-鿿]+')
_LATIN = re.compile(r'[a-z]{3,}')


def enabled():
    value = os.environ.get('CJ_LIO_MEMORY_SAVE_PROOF', 'off')
    if value not in ('off', 'on'):
        logging.getLogger('cj_usage.audit').info('LIO_MEMORY_SAVE_PROOF_INVALID')
        return False
    return value == 'on'


def _claimed(sentence):
    """What an affirmative saved claim in `sentence` names, or None when the sentence is no such claim."""
    text = ' '.join(sentence.split()).replace('’', "'")
    if len(text) > _MAX_SENTENCE:
        return None
    if _HAN.search(text):
        patterns, open_words = _ZH, _OPEN_ZH
    else:
        patterns, open_words = _EN, _OPEN_EN
    if open_words.search(text):
        return None
    for pattern in patterns:
        found = pattern.search(text)
        if found:
            return found.group('what')
    return None


def _words(text):
    """(latin stems, han bigrams) that can identify a preference."""
    latin = {word[:5] for word in _LATIN.findall(text.lower()) if word not in _STOP_EN}
    han = {run[i:i + 2] for run in _HAN.findall(text) for i in range(len(run) - 1)} - _STOP_ZH
    return latin, han


def _supported(what, texts):
    if not texts:
        return False
    latin, han = _words(what)
    if not latin and not han:
        return True   # "your preference is saved": names nothing, and something is saved
    saved_latin, saved_han = _words('\n'.join(texts))
    if latin & saved_latin or han & saved_han:
        return True
    return not ((latin and saved_latin) or (han and saved_han))   # nothing in the same script to compare with


def unproved(text, texts):
    """Positions in `_SENTENCE_END.split(text)` of saved claims that none of `texts` (this RUN's saved items) supports."""
    found = []
    for index, sentence in enumerate(_SENTENCE_END.split(text)):
        what = _claimed(sentence)
        if what is not None and not _supported(what, texts):
            found.append(index)
    return found[:_MAX]


def unproved_effect(text, status, texts):
    """The effect for a finished answer, or None. Only with the switch on and a status that says which items are saved."""
    if not enabled() or status not in ('saved', 'empty') or texts is None:
        return None
    found = unproved(text, texts)
    return EFFECT + ','.join(map(str, found)) if found else None


def saved_texts(messages):
    """The texts of the saved items in the messages an answer is given; None when they cannot be read."""
    import json
    from .lio_plan_memory import given_payload
    payload = given_payload(messages)
    if payload is None:
        return ()
    try:
        return tuple(item['text'] for item in json.loads(payload)['items'])
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


def without_unproved(text, effect, chinese):
    """`text` with the sentences `effect` names replaced, once, by the fixed "in this chat" sentence. A malformed effect
    changes nothing."""
    from .lio_context import FOLLOW_THIS_TURN
    body = effect[len(EFFECT):]
    if not re.fullmatch(r'\d{1,6}(?:,\d{1,6}){0,%d}' % (_MAX - 1), body, re.ASCII):
        return text
    named = {int(n) for n in body.split(',')}
    kept, replaced = [], False
    for index, part in enumerate(_SENTENCE_END.split(text)):
        if index not in named:
            kept.append(part)
        elif not replaced:
            lead = part[:len(part) - len(part.lstrip())]
            tail = part[len(part.rstrip()):]
            kept.append(lead + FOLLOW_THIS_TURN[0 if chinese else 1] + tail)
            replaced = True
    return ''.join(kept)
