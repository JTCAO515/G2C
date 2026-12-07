"""F8 (61): CJ_LIO_OPENING_FILTER drops a leading self-introduction from the ordinary answer; off (the default)
the worker's answer is byte for byte the model's."""
import os
from unittest.mock import patch

import pytest

from cj_agent.worker import RunWorker
from cj_message.lio_context import LioCitation, LioOriginal
from cj_message.lio_opening import applies, opening_filter_enabled, without_opening_intro
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_followups import Messages

# Constructed by C2 after the 12-02 seat report (no screenshot or original text exists; not reproduced with a real
# model, decided by the 61 coordinator on 12-03); shaped like the reported line.
INTRO_ZH = '我是 Lio，帮你规划中国旅行：行程、交通、支付、景点都可以问。'
BODY_ZH = '从人民广场去外滩，坐地铁 2 号线到南京东路站，出站步行约 10 分钟。'
INTRO_EN = "I'm Lio, your China travel helper: trips, transport, payments and sights. "
BODY_EN = 'From People\'s Square, take Metro Line 2 to East Nanjing Road and walk about 10 minutes.'


@pytest.fixture(autouse=True)
def clean_switch():
    with patch.dict(os.environ):
        os.environ.pop('CJ_LIO_OPENING_FILTER', None)
        yield


def filtered(*chunks):
    return list(without_opening_intro(iter(chunks)))


def text_of(chunks):
    return ''.join(c for c in chunks if isinstance(c, str))


@pytest.mark.parametrize('text,expected', [
    (INTRO_ZH + BODY_ZH, BODY_ZH),
    (INTRO_EN + BODY_EN, BODY_EN),
    ('你好！' + INTRO_ZH + '\n\n' + BODY_ZH, BODY_ZH),
    ('你好，' + INTRO_ZH + BODY_ZH, BODY_ZH),
    ('Hi! ' + INTRO_EN + BODY_EN, BODY_EN),
    ('Hello! ' + INTRO_EN + BODY_EN, BODY_EN),
    ('我是Lio，你的中国旅行助手。' + BODY_ZH, BODY_ZH),
    ('我是  Lio，帮你规划行程。' + BODY_ZH, BODY_ZH),
    ('I am Lio, here to help! ' + BODY_EN, BODY_EN),
])
def test_a_leading_introduction_is_dropped(text, expected):
    # whole, one character at a time, and in uneven pieces: the same result every way
    assert text_of(filtered(text)) == expected
    assert text_of(filtered(*tuple(text))) == expected
    assert text_of(filtered(*(text[i:i + 3] for i in range(0, len(text), 3)))) == expected


@pytest.mark.parametrize('text', [
    BODY_ZH, BODY_EN,
    '我是说，' + BODY_ZH,                              # "我是" that is not "我是 Lio"
    'I am Lionel\'s guide? ' + BODY_EN,               # a longer word, not the name
    BODY_ZH + INTRO_ZH,                               # an introduction later in the answer is not the opening
    '我是 Lio' + '，' * 200 + BODY_ZH,                  # an "opening" too long to be a stock introduction
    INTRO_ZH,                                         # the whole answer: kept rather than emptied
    # a sentence that merely mentions Lio is body text, never the stock introduction
    'Lio 帮你查过了：' + BODY_ZH,
    '这条路线 Lio 帮你规划好了。' + BODY_ZH,
    'Lio checked the timetable. ' + BODY_EN,
    '我是 Lio。' + BODY_ZH,                            # the name alone, no offer of what Lio does
    'I am Lio. ' + BODY_EN,
    '我是 Lio 的老用户推荐来的吗？' + BODY_ZH,
    'Hey, the Bund is best at night. ' + BODY_EN,     # a greeting not followed by an introduction
    '你好，' + BODY_ZH,
    "I'm Lionel's friend, any tips? " + BODY_EN,           # "我是 Lio" inside another phrase, no offer
    '', '   ',
])
def test_anything_else_passes_unchanged(text):
    assert text_of(filtered(text)) == text
    assert text_of(filtered(*tuple(text))) == text
    assert text_of(filtered(*(text[i:i + 3] for i in range(0, len(text), 3)))) == text


def test_non_text_chunks_pass_through_in_order_while_the_opening_is_held():
    cite = LioCitation('k', 't', 'https://example.org', None)
    out = filtered('我是 Lio，', cite, '帮你规划。', BODY_ZH)
    assert out[0] is cite and text_of(out) == BODY_ZH
    assert filtered(cite) == [cite]


def test_a_closed_stream_closes_the_model_stream():
    closed = []

    def model():
        try:
            yield INTRO_ZH + BODY_ZH
            yield '更多'
        finally:
            closed.append(True)

    stream = without_opening_intro(model())
    next(stream)
    stream.close()
    assert closed == [True]


def test_questions_about_lio_itself_are_exempt():
    for question in ('你是谁？', '你能做什么', 'who are you', 'What can you do?', '你是谁，能帮我规划上海吗'):
        assert not applies(question), question
    for question in ('从人民广场怎么去外滩？', 'How do I pay for the metro?'):
        assert applies(question), question


def test_the_switch_is_off_by_default_and_rejects_bad_values():
    assert opening_filter_enabled() is False
    os.environ['CJ_LIO_OPENING_FILTER'] = 'on'
    assert opening_filter_enabled() is True
    os.environ['CJ_LIO_OPENING_FILTER'] = 'yes'
    with pytest.raises(ValueError):
        opening_filter_enabled()


class Tools:
    commits_layout = True

    def __init__(self, chunks):
        self.chunks = chunks

    def answer(self, worker, binding, inputs, **kwargs):
        yield from self.chunks


def worker_answer(question, chunks, env=(), locale='zh'):
    os.environ.update(dict(env))
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages(question), runs=runs, provider=None, tools=Tools(chunks),
                       drafts=Drafts(), lio_original=lambda binding: LioOriginal(locale, None))
    outcome, = worker.process()
    assert outcome.status == 'completed'
    return runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1)).text


def test_worker_off_the_answer_is_the_model_text():
    chunks = ('你好！', INTRO_ZH, BODY_ZH)
    assert worker_answer('从人民广场怎么去外滩？', chunks) == ''.join(chunks)
    assert worker_answer('从人民广场怎么去外滩？', chunks, {'CJ_LIO_OPENING_FILTER': 'off'}) == ''.join(chunks)


def test_worker_on_drops_the_opening_introduction():
    assert worker_answer('从人民广场怎么去外滩？', ('你好！', INTRO_ZH, BODY_ZH), {'CJ_LIO_OPENING_FILTER': 'on'}) == BODY_ZH
    assert worker_answer('How do I get to the Bund?', (INTRO_EN, BODY_EN), {'CJ_LIO_OPENING_FILTER': 'on'}, 'en') == BODY_EN


def test_worker_on_keeps_the_introduction_when_asked_who_lio_is():
    chunks = (INTRO_ZH, BODY_ZH)
    assert worker_answer('你是谁，能帮我去外滩吗', chunks, {'CJ_LIO_OPENING_FILTER': 'on'}) == ''.join(chunks)


def test_worker_a_bad_switch_value_is_not_silently_off():
    # Like CJ_LIO_MEMORY_GUARD and the other Lio switches: a typo stops the turn loudly.
    os.environ['CJ_LIO_OPENING_FILTER'] = 'yes'
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('从人民广场怎么去外滩？'), runs=runs, provider=None,
                       tools=Tools((BODY_ZH,)), drafts=Drafts(), lio_original=lambda binding: LioOriginal('zh', None))
    with pytest.raises(ValueError):
        worker.process()
