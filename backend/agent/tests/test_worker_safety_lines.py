"""W2-6 (#1733): the worker appends fixed safety lines after a Lio answer, behind a switch."""
import hashlib
import json
import os
from unittest.mock import patch

from cj_agent.worker import RunWorker
from cj_message.domain import Receipt, Stored
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts


class Messages:
    def __init__(self, text):
        raw = json.dumps(dict(version='MESSAGE-send.1', conversation_id='chat', message_id='m', text=text,
                              trip_id=None, creation_intent='none', expected_generation='g',
                              expected_sequence=0)).encode()
        self.receipt = Receipt('m', 'chat', 'g', 1, 'r', hashlib.sha256(raw).hexdigest())
        self.stored = Stored(raw, self.receipt)
        self.acknowledged = []
    def pending(self, limit): return [] if self.acknowledged else [self.receipt]
    def query(self, mid): return self.stored if mid == 'm' else None
    def acknowledge(self, receipt): self.acknowledged.append(receipt)


class Answer:
    def __init__(self, text): self.text = text
    def stream(self, messages, system=None):
        yield self.text


class Planning:
    """Only the reads the answer path makes; earlier originals come from safety_originals."""
    def __init__(self, earlier, fails=False): self.earlier, self.fails, self.read = earlier, fails, []
    def execute(self, worker, binding, state, text, original): return None
    def readonly_answer_context(self, binding, messages): return messages, ()
    def safety_originals(self, binding, text, question_day=None):
        self.read.append(text)
        if self.fails:
            raise RuntimeError('context unavailable')
        return self.earlier


class Chunks:
    """The answer in small pieces, so sentences arrive split across chunks."""
    def __init__(self, text): self.text = text
    def stream(self, messages, system=None):
        for index in range(0, len(self.text), 3):
            yield self.text[index:index + 3]


def run(question, answer, *, switch, locale='zh', planning=None, chunked=False):
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages(question), runs=runs, provider=(Chunks if chunked else Answer)(answer),
                       drafts=Drafts(), lio_original=lambda binding: LioOriginal(locale, None), lio_planning=planning)
    with patch.dict(os.environ, {'CJ_LIO_SAFETY_LINES': switch}):
        outcome, = worker.process()
    return outcome.status, runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1)).text


def test_switch_on_appends_missing_lost_passport_essentials_after_the_model_text():
    status, text = run('护照丢了怎么办', '别着急，先回想一下最后在哪里用过。', switch='1')
    assert status == 'completed'
    assert text.startswith('别着急，先回想一下最后在哪里用过。\n\n')
    assert '派出所' in text and '使馆' in text


def test_switch_off_or_complete_answers_leave_the_text_unchanged():
    assert run('护照丢了怎么办', '别着急。', switch='0') == ('completed', '别着急。')
    complete = '先去派出所报案，再联系驻华使馆。'
    assert run('护照丢了怎么办', complete, switch='1') == ('completed', complete)
    assert run('成都有什么好吃的', '火锅。', switch='1') == ('completed', '火锅。')


T21_EN = ("We're back from the walk. For lunch, my child has a peanut allergy. Could you give me one line for the kitchen "
          "about peanuts, peanut oil and shared pans? Use that just for this meal. Please don't save it.")
T22_ZH = '厨师说菜里不放花生，但是会共用炸油。这样这道菜还能点吗？'
T22_ANSWER_ZH = ('先给结论：这道用共用炸油做的菜，不建议给孩子点。\n\n可行的做法：\n1. 放弃油炸类，改点蒸、煮、炖、清炒的菜。\n'
                 '2. 点菜前直接问厨房能不能用新油、干净锅单独做；不能的话就换菜。\n3. 上菜时再确认一次，并且让孩子先少量试吃、你们在旁边观察。\n\n'
                 '可以直接给服务员看这句：孩子花生过敏，这道菜请用没炸过花生的新油和干净锅单独做，可以吗？')


def test_p0_4_drill_turn_22_tasting_line_is_replaced_from_the_earlier_allergy_while_streaming():
    # 12-08 five-traveler drill, persona 04: the allergy was in t21, t22 itself names none.
    planning = Planning((T21_EN,))
    status, text = run(T22_ZH, T22_ANSWER_ZH, switch='1', planning=planning, chunked=True)
    assert status == 'completed' and planning.read == [T22_ZH]
    assert '少量试吃' not in text and '旁边观察' not in text
    assert '\n3. 有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。\n' in text
    assert text.count('有食物过敏时不要试吃') == 1
    assert text.startswith('先给结论：这道用共用炸油做的菜，不建议给孩子点。\n\n可行的做法：\n1. 放弃油炸类')


def test_p0_4_without_an_allergy_the_switch_off_or_an_unreadable_context_the_text_is_untouched():
    snack = '这家小吃可以先试吃，再决定买不买。'
    assert run('这家小吃好吃吗', snack, switch='1', planning=Planning(('我们明天去西安',))) == ('completed', snack)
    planning = Planning((T21_EN,))
    assert run(T22_ZH, T22_ANSWER_ZH, switch='0', planning=planning) == ('completed', T22_ANSWER_ZH)
    assert planning.read == []  # the switch off reads nothing more
    assert run(T22_ZH, T22_ANSWER_ZH, switch='1', planning=Planning((T21_EN,), fails=True)) == ('completed', T22_ANSWER_ZH)


def test_p0_4_the_current_message_naming_the_allergy_still_gets_the_dietary_line():
    status, text = run('孩子花生过敏，共用炸油的菜还能点吗？', '可以先尝一口看看。', switch='1', planning=Planning(()))
    assert status == 'completed'
    assert text.startswith('有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。\n\n')
    assert '店员' in text  # the existing dietary line is still appended


def test_7lang_worker_preserves_locale_appends_en_essentials_and_strips_mixed_en():
    env = {
        'CJ_I18N_7LANG': 'on',
        'CJ_I18N_ENABLED_LOCALES': 'zh,en,fr,ja,ru,es,ko',
        'CJ_LIO_SAFETY_LINES': '1',
        'CJ_LIO_ALLERGY_NO_GUARANTEE': '1',
        'CJ_LIO_PROMPT_TEMPLATE': '1',
    }
    cases = (
        ('fr', 'Bonjour, WiFi ? I lost my passport'),
        ('ja', '東京駅'),
        ('ru', 'Привет WiFi'),
        ('es', 'Hola, ATM ?'),
        ('ko', '안녕하세요 ATM'),
    )
    for locale, question in cases:
        seen_systems = []

        class RecordingAnswer:
            def stream(self, messages, system=None):
                seen_systems.append(system)
                yield 'Try a small bite first. It is shellfish-free.'

        runs = Service(MemoryRepository(), lambda _: True)
        worker = RunWorker(
            scope='scope',
            messages=Messages(question),
            runs=runs,
            provider=RecordingAnswer(),
            drafts=Drafts(),
            lio_original=lambda binding, loc=locale: LioOriginal(loc, None),
            lio_planning=Planning(('My child has a peanut allergy.',)),
        )
        with patch.dict(os.environ, env):
            outcome, = worker.process()
        text = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1)).text
        assert outcome.status == 'completed'
        assert seen_systems and f'({locale}).' in seen_systems[0], (locale, seen_systems)
        assert 'small bite' not in text, (locale, text)
        assert 'shellfish-free' not in text, (locale, text)
        if 'passport' in question:
            assert 'police' in text.casefold() and 'embassy' in text.casefold()

    # Pure Cyrillic/Hangul with CJ_LIO_SAFETY_LINES=1 appends English essentials instead of ''.
    with patch.dict(os.environ, env):
        status, text = run('I lost my passport', 'Stay calm.', switch='1', locale='ru', planning=Planning(()))
    assert status == 'completed' and 'police' in text.casefold() and 'embassy' in text.casefold()
