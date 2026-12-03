"""F8 (61): a backstop that drops a self-introduction the model opens an ordinary answer with.

The prompts already say not to start with a greeting or a self-introduction (`lio_context.PERSONA`, the template's
OPENING rule); on 12-02 a seat still saw answers open with a sentence like "我是 Lio，帮你规划中国旅行：行程、交通、
支付、景点都可以问". This filter is code, not prompt: behind CJ_LIO_OPENING_FILTER (off by default; off, the worker
passes the model's chunks through untouched), it holds back the start of the streamed answer until the first
sentence is complete, and drops that sentence (with a greeting in front of it) only when it starts with "我是 Lio" /
"I'm Lio" / "I am Lio" AND goes on to say what Lio does (helper, planning, "ask me about ..."). A sentence that
merely mentions Lio, or "我是 Lio。" with nothing after it, is kept. Nothing else in the answer is changed.

It never applies when the traveler asked who Lio is or what it can do (the fixed self-description answers those),
and it never empties an answer: an answer that is nothing but the introduction is kept as written.
"""
import os
import re
from contextlib import closing, nullcontext

from .lio_context import _CAPABILITY_QUESTION, _SELF_QUESTION

SWITCH = 'CJ_LIO_OPENING_FILTER'
# An opening sentence longer than this is not a stock introduction; the held-back text is released as is.
MAX_OPENING = 160

_GREETING = re.compile(r'\s*(?:(?:你好|您好|嗨|哈喽|hi|hello|hey)(?:呀|啊|哦)?[!！,，.。~～]*\s*)?', re.I)
_INTRO = re.compile(r'(?:我是\s*Lio|I[\'’]m\s+Lio|I\s+am\s+Lio)(?![A-Za-z0-9_])', re.I)
# The rest of an introduction sentence that says what Lio does: the stock "我是 Lio，帮你……都可以问" shape.
_OFFER = re.compile(r'帮|助手|规划|旅行|行程|交通|支付|景点|可以问|问我|'
                    r'(?<![A-Za-z])(?:help|helper|assistant|guide|plan|planning|travel|trips?|ask me)(?![A-Za-z])', re.I)
# The end of the opening sentence: Chinese or English sentence punctuation, or a line break. A colon does not end it.
_END = re.compile(r'[。！？!?\n]|\.(?=\s|$)')


def opening_filter_enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit ' + SWITCH + ' value required')
    return value == 'on'


def applies(question):
    """False when the traveler asked about Lio itself; then an introduction is the answer, not filler."""
    question = question.strip()
    return _SELF_QUESTION.search(question) is None and _CAPABILITY_QUESTION.search(question) is None


_GREETINGS = ('你好', '您好', '嗨', '哈喽', 'hi', 'hello', 'hey')
_INTROS = ('我是lio', "i'mlio", 'i’mlio', 'iamlio')


def _could_grow(held, rest):
    """True while the text so far is still the start of a greeting or of "我是 Lio" / "I'm Lio" (spaces ignored), so
    a stream that arrives a character at a time is decided exactly as the same text arriving whole."""
    start = held.lstrip().lower()
    if start and any(word.startswith(start) for word in _GREETINGS):
        return True
    candidate = re.sub(r'\s+', '', rest).lower()
    return any(form.startswith(candidate) for form in _INTROS)


def _decide(held, final):
    """`(decided, text)` for the held-back opening: the text to release, or `(False, None)` to keep holding."""
    rest = held[_GREETING.match(held).end():]
    if not rest.strip():
        return (True, held) if final else (False, None)
    intro = _INTRO.match(rest)
    if intro is None:
        # Not (yet) an introduction. Keep holding only while what is there could still grow into one.
        return (True, held) if final or not _could_grow(held, rest) or len(held) > MAX_OPENING else (False, None)
    end = _END.search(rest, intro.end())
    if end is None:
        return (True, held) if final or len(held) > MAX_OPENING else (False, None)
    if _OFFER.search(rest, intro.end(), end.start()) is None:
        return True, held   # "我是 Lio" without saying what it does: not the stock introduction
    remainder = rest[end.end():].lstrip()
    if not remainder and final:
        return True, held   # the whole answer is the introduction: keep it rather than send nothing
    if not remainder:
        return False, None  # the rest of the answer has not arrived yet
    return True, remainder


def without_opening_intro(chunks):
    """The worker's answer chunks with a leading self-introduction dropped. Non-text chunks (layout, citations,
    tool progress, destinations, hints) pass through at once and in order; only the opening text is held back."""
    held, decided = '', False
    with closing(chunks) if hasattr(chunks, 'close') else nullcontext():
        for chunk in chunks:
            if decided or not isinstance(chunk, str):
                yield chunk
                continue
            held += chunk
            ready, text = _decide(held, False)
            if ready:
                decided, held = True, ''
                if text:
                    yield text
        if not decided and held:
            yield _decide(held, True)[1]
