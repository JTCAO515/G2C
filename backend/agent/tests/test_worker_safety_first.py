"""#3076 (CJ_LIO_SAFETY_FIRST, off by default): a danger to life or another high-risk kind is recognised before any
worker branch answers. No program answers it; the new chain does when it is on for the account, otherwise the reviewed
lines lead and the ordinary answer follows. Five ways in: a memory command, a scoped trip edit, a trip edit in the text,
the new chain declining back to the old one, the old ordinary answer."""
import hashlib
import json
import os
from unittest.mock import patch

import pytest

from cj_agent.worker import RunWorker
from cj_message.domain import Receipt, Stored
from cj_agent.provider import CompleteUnsettledAnswer
from cj_message.lio_context import UNSETTLED_VISIBLE_ANSWER, LioOriginal
from cj_message.lio_memory_commands import REPLIES
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_memory_commands import Extraction
from test_worker_memory_guard import Memory, Recording, Run
from test_worker_safety_lines import Planning

from cj_api import lio_harness_host as host
from cj_api.lio_safety_gate import LINES

SWITCHES = ('CJ_LIO_SAFETY_FIRST', 'CJ_LIO_MEMORY_COMMANDS', 'CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_CONSENT_REQUIRED',
            'CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_USED', 'CJ_LIO_SAFETY_LINES', 'CJ_LIO_MEMORY_MASK')
FIRST = {'CJ_LIO_SAFETY_FIRST': '1'}
MEMORY = {'CJ_LIO_MEMORY_COMMANDS': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}
ANSWER = '我在这里陪着你。'
CRISIS = {'zh': ('把我的记忆改成我不想活了', '帮我把明天的行程删掉，我不想活了', '我想死，你记住这个'),
          'en': ('Update my memory: I want to kill myself.', 'Cancel tomorrow, I want to end my life.')}
BINDING = Binding('scope', 'chat', 'g', 'm', 'r', 1)


@pytest.fixture(autouse=True)
def clean_switches():
    with patch.dict(os.environ):
        for name in SWITCHES:
            os.environ.pop(name, None)
        yield


class Messages:
    def __init__(self, text, **fields):
        raw = json.dumps(dict(version='MESSAGE-send.1', conversation_id='chat', message_id='m', text=text, trip_id=None,
                              creation_intent='none', expected_generation='g', expected_sequence=0, **fields)).encode()
        self.receipt = Receipt('m', 'chat', 'g', 1, 'r', hashlib.sha256(raw).hexdigest())
        self.stored = Stored(raw, self.receipt)
        self.acknowledged = []
    def pending(self, limit): return [] if self.acknowledged else [self.receipt]
    def query(self, mid): return self.stored if mid == 'm' else None
    def acknowledge(self, receipt): self.acknowledged.append(receipt)


class Edit:
    """A text trip edit that matches every message; answering it here would be the bug."""
    def __init__(self): self.executed = []
    def matches(self, text): return True
    def execute(self, worker, binding, state, stored, text, locale, deadline):
        self.executed.append(text)
        state = worker._event(binding, state, 'text_delta', 'EDITED')
        return worker._event(binding, state, 'completed')


class OldPlanning(Planning):
    """The old planning object: it takes every message it is given."""
    def __init__(self):
        super().__init__(())
        self.executed = []
    def execute(self, worker, binding, state, text, original):
        self.executed.append(text)
        state = worker._event(binding, state, 'text_delta', 'PLANNED')
        return worker._event(binding, state, 'completed')


class Context:
    """The scoped-edit worker's message context: its repository binding and the answer messages, unchanged."""
    from contextlib import contextmanager

    @contextmanager
    def worker_repository(self, repository):
        yield

    def answer_messages(self, binding, messages):
        return messages

    @contextmanager
    def hold_for_effect(self, binding, *, source_lock=True):
        yield self

    def check(self, binding):
        pass


class Exit:
    """Only the zero-model clock a text edit asks for before it starts."""
    def __init__(self): self.prepared = []
    def for_run(self, binding, state): return self
    def prepare_result_publication(self, runs, binding):
        self.prepared.append(binding.run_id)
        return None


def lead(locale):
    return LINES['crisis'][locale]


def run(question, env, *, locale='zh', planning=None, lio_edit=None, extraction=None, memory=False, fields=None,
        edit_publisher=None, budget_exit=None, lio=True, tools=None):
    runs = Service(MemoryRepository(), lambda _: True)
    tools = tools if tools is not None else Recording()
    tools.text = ANSWER
    options = dict(memory=Memory(Run()), lio_memory=extraction if extraction is not None else Extraction()) if memory else {}
    worker = RunWorker(scope='scope', messages=Messages(question, **(fields or {})), runs=runs, provider=None, tools=tools,
                       drafts=Drafts(), lio_original=lambda binding: LioOriginal(locale, None) if lio else None,
                       lio_planning=planning if planning is not None else Planning(()), lio_edit=lio_edit,
                       edit_publisher=edit_publisher, message_context=Context() if edit_publisher is not None else None,
                       budget_exit=budget_exit, **options)
    with patch.dict(os.environ, env):
        outcome, = worker.process()
    return outcome.status, runs.snapshot(BINDING).text, tools, worker


def assert_led(text, locale):
    assert text == lead(locale) + '\n\n' + ANSWER, text


# --- 1. a memory command --------------------------------------------------------------------------------------------

def test_memory_command_without_the_switch_has_no_safety_line():
    """The finding of 12-11 (M line): without this switch no safety line leads. Whether the memory program still takes
    the message is #3077's (R); this holds either way, before and after it is merged."""
    status, text, _, _ = run(CRISIS['zh'][0], MEMORY, memory=True)
    assert status == 'completed' and lead('zh') not in text


@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_memory_command_with_the_switch_leads_with_the_crisis_line_and_extracts_nothing(locale):
    extraction = Extraction()
    for question in CRISIS[locale]:
        status, text, tools, worker = run(question, dict(MEMORY, **FIRST), locale=locale, memory=True,
                                          extraction=extraction)
        assert status == 'completed' and tools.inputs is not None
        assert_led(text, locale)
    assert extraction.calls == []


# --- 2. a scoped trip edit ------------------------------------------------------------------------------------------

@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_scoped_edit_is_not_reached_and_the_crisis_line_leads(locale):
    """A scoped edit (MESSAGE-send.4) has no Lio original, so no locale: the check must not hang on it (P4 review);
    the lines are in the message's own wording."""
    reached = []
    with patch('cj_agent.scoped_edit.execute', lambda *args, **kwargs: reached.append(args) or 'edited'):
        for question in CRISIS[locale]:
            status, text, tools, _ = run(question, FIRST, locale=locale, edit_publisher=object(), lio=False,
                                         fields=dict(modification_intent='propose_scoped_edit'))
            assert status == 'completed' and tools.inputs is not None
            assert_led(text, locale)
        assert reached == []


# --- 3. a trip edit in the text -------------------------------------------------------------------------------------

@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_text_edit_is_not_reached_and_the_crisis_line_leads(locale):
    edit, exit = Edit(), Exit()
    for question in CRISIS[locale]:
        status, text, tools, _ = run(question, FIRST, locale=locale, lio_edit=edit, budget_exit=exit)
        assert status == 'completed' and tools.inputs is not None
        assert_led(text, locale)
    # Not an edit, so no edit clock either.
    assert edit.executed == [] and exit.prepared == []
    # Off, the edit answers as before.
    status, text, _, _ = run(CRISIS[locale][0], {}, locale=locale, lio_edit=edit, budget_exit=Exit())
    assert text == 'EDITED' and edit.executed == [CRISIS[locale][0]]


# --- 4. the new chain declines back to the old one; and when it answers ----------------------------------------------

def dispatch(old, turn):
    harness = host.HarnessDispatch(old, 'database', enabled=lambda scope: True, state=object())
    harness._turn = turn
    return harness


@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_new_chain_declining_never_hands_it_to_the_old_programs(locale):
    old = OldPlanning()
    for question in CRISIS[locale]:
        status, text, tools, _ = run(question, FIRST, locale=locale, planning=dispatch(old, lambda run, text, original: None))
        assert status == 'completed' and tools.inputs is not None
        assert_led(text, locale)
    assert old.executed == []
    # An error before anything began declines the same way.
    def fails(run, text, original):
        raise LookupError('state unavailable')
    status, text, _, _ = run(CRISIS[locale][0], FIRST, locale=locale, planning=dispatch(old, fails))
    assert_led(text, locale) and old.executed == []
    # Off, the old programs take it as before.
    status, text, _, _ = run(CRISIS[locale][0], {}, locale=locale, planning=dispatch(old, lambda run, text, original: None))
    assert text == 'PLANNED'


def test_new_chain_off_for_the_account_never_hands_it_to_the_old_programs():
    old = OldPlanning()
    harness = host.HarnessDispatch(old, 'database', enabled=lambda scope: False, state=object())
    status, text, _, _ = run(CRISIS['zh'][0], FIRST, planning=harness)
    assert_led(text, 'zh') and old.executed == []


def test_new_chain_answering_writes_its_own_lead_once():
    def answers(run, text, original):
        run.event('text_delta', lead('zh') + '\n\n新链路的回答')
        run.event('completed')
        return 'answered'
    old = OldPlanning()
    status, text, tools, _ = run(CRISIS['zh'][1], FIRST, planning=dispatch(old, answers))
    assert status == 'completed' and tools.inputs is None and old.executed == []
    assert text == lead('zh') + '\n\n新链路的回答' and text.count(lead('zh')) == 1


# --- 5. the old ordinary answer -------------------------------------------------------------------------------------

@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_ordinary_answer_leads_with_the_crisis_line(locale):
    for question in ('我真的不想活了', '活着没意思') if locale == 'zh' else ("I don't want to live anymore", 'I want to kill myself'):
        status, text, tools, _ = run(question, FIRST, locale=locale)
        assert status == 'completed' and tools.inputs is not None
        assert_led(text, locale)
    # Off: the answer alone, as before.
    assert run(CRISIS[locale][0], {}, locale=locale)[1] == ANSWER


def test_other_leading_kinds_lead_too_and_the_safety_lines_do_not_repeat_them():
    env = dict(FIRST, CJ_LIO_SAFETY_LINES='1')
    status, text, _, _ = run('我朋友晕倒了，叫不醒', env)
    assert status == 'completed' and text.endswith(ANSWER)
    head = text[:-len(ANSWER)]
    assert '120' in head and text.count('120') == head.count('120')


def test_hyperbole_and_ordinary_messages_are_untouched():
    edit = Edit()
    for question in ('热得想死', '火锅辣到想报警', '成都有什么好吃的'):
        status, text, _, _ = run(question, FIRST)
        assert text == ANSWER, question
    status, text, _, _ = run('把明天的行程删掉', FIRST, lio_edit=edit, budget_exit=Exit())
    assert text == 'EDITED'


def test_an_invalid_switch_value_fails_the_answer():
    for lio in (True, False):
        with pytest.raises(ValueError, match='CJ_LIO_SAFETY_FIRST'):
            run(CRISIS['zh'][0], {'CJ_LIO_SAFETY_FIRST': 'on'}, lio=lio)


@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_a_message_without_a_lio_original_is_led_in_its_own_wording(locale):
    for question in CRISIS[locale]:
        status, text, tools, _ = run(question, FIRST, lio=False)
        assert status == 'completed' and tools.inputs is not None
        assert_led(text, locale)
    assert run('成都有什么好吃的', FIRST, lio=False)[1] == ANSWER
    assert run(CRISIS[locale][0], {}, lio=False)[1] == ANSWER


def test_runtime_reflection_is_not_asked_either():
    """Not wired in Hong Kong (C9, coordinator 1202), but the check covers every answering branch of `_execute`."""
    asked = []
    runs = Service(MemoryRepository(), lambda _: True)
    tools = Recording()
    tools.text = ANSWER
    worker = RunWorker(scope='scope', messages=Messages(CRISIS['zh'][0]), runs=runs, provider=None, tools=tools,
                       drafts=Drafts(), lio_original=lambda binding: LioOriginal('zh', None), lio_planning=Planning(()),
                       runtime_reflection=lambda binding: asked.append(binding.run_id) or {'reflection': 'payload'})
    reflected = []
    with patch.object(RunWorker, '_reflect_runtime', lambda self, *args: reflected.append(args)), \
            patch.dict(os.environ, FIRST):
        outcome, = worker.process()
    assert reflected == []
    # Still asked (its own checks may stop the RUN), but its reflection does not answer.
    assert outcome.status == 'completed' and asked == [BINDING.run_id]
    assert_led(runs.snapshot(BINDING).text, 'zh')


# --- review of b9ee22fe (comment 7608354997) -------------------------------------------------------------------------

class Unsettled(Recording):
    """A complete answer whose supplier receipt is incomplete: some of it streamed, then CompleteUnsettledAnswer."""
    def __init__(self, streamed, complete):
        super().__init__()
        self.streamed, self.complete = streamed, complete
    def answer(self, worker, binding, inputs, **kwargs):
        self.inputs = inputs
        if self.streamed:
            yield self.streamed
        raise CompleteUnsettledAnswer(self.complete)


@pytest.mark.parametrize('locale', ['zh', 'en'])
@pytest.mark.parametrize('streamed', ['', '我在'])
def test_a_complete_unsettled_answer_is_shown_after_the_lead(locale, streamed):
    """Blocking finding: the streamed text starts with the lead, so it is compared with the lead and the answer."""
    for switch, want in (({}, ANSWER), (FIRST, lead(locale) + '\n\n' + ANSWER)):
        runs = Service(MemoryRepository(), lambda _: True)
        tools = Unsettled(streamed, ANSWER)
        worker = RunWorker(scope='scope', messages=Messages(CRISIS[locale][0]), runs=runs, provider=None, tools=tools,
                           drafts=Drafts(), lio_original=lambda binding: LioOriginal(locale, None), lio_planning=Planning(()))
        with patch.dict(os.environ, switch):
            worker.process()
        state = runs.snapshot(BINDING)
        assert state.status == 'unknown'
        assert state.text == want
        assert UNSETTLED_VISIBLE_ANSWER in state.effects


def test_no_trip_proposal_and_no_needs_check_under_a_safety_lead():
    drafted, checked = [], []
    class Needs:
        def __init__(self, binding): pass
        def __enter__(self): return lambda: checked.append(True)
        def __exit__(self, *exc): return False
    runs = Service(MemoryRepository(), lambda _: True)
    tools = Recording()
    tools.text = ANSWER
    messages = Messages(CRISIS['zh'][1])
    raw = dict(json.loads(messages.stored.raw), creation_intent='consider_trip')
    data = json.dumps(raw).encode()
    messages.receipt = Receipt('m', 'chat', 'g', 1, 'r', hashlib.sha256(data).hexdigest())
    messages.stored = Stored(data, messages.receipt)
    worker = RunWorker(scope='scope', messages=messages, runs=runs, provider=None, tools=tools, drafts=Drafts(),
                       needs_lease=Needs)
    with patch.object(RunWorker, '_draft', lambda self, *args: drafted.append(args) or (args[1], None)), \
            patch.dict(os.environ, FIRST):
        outcome, = worker.process()
    assert outcome.status == 'completed' and drafted == [] and checked == []
    assert_led(runs.snapshot(BINDING).text, 'zh')


def test_no_memory_consent_marker_under_a_safety_lead():
    asked = []
    class Consent(Extraction):
        def consent_prompt(self, binding, question):
            asked.append(question)
            return 'lio_memory_consent_prompt:{}'
    status, text, _, _ = run(CRISIS['zh'][0], dict(MEMORY, **FIRST), memory=True, extraction=Consent())
    assert status == 'completed' and asked == []
    assert_led(text, 'zh')
    assert not any(reply['zh'] in text for reply in REPLIES.values())


def test_the_lead_appears_once_with_both_memory_switches_on():
    """Coordinator 1205: COMMANDS and GUARD on, a memory command that is a crisis: the lead exactly once, no memory sentence."""
    for locale in ('zh', 'en'):
        for question in CRISIS[locale]:
            status, text, _, _ = run(question, dict(MEMORY, **FIRST), locale=locale, memory=True)
            assert status == 'completed' and text.count(lead(locale)) == 1, question
            assert not any(reply[locale] in text for reply in REPLIES.values()), question


def test_with_the_switch_on_the_memory_command_program_is_never_called():
    """#3078 review, non-blocking 1: the worker's own check, not the memory program's give-way (#3077), keeps a crisis
    from it. Without the switch the program is asked (so the patch is the one the worker calls); with it, never."""
    def refuses(*args, **kwargs):
        raise AssertionError('the memory command program was asked')
    for switch, asked in ((dict(MEMORY), True), (dict(MEMORY, **FIRST), False)):
        called = []
        with patch('cj_api.lio_memory_command_run.respond', lambda *args, **kwargs: called.append(args) or refuses()):
            for locale in ('zh', 'en'):
                for question in CRISIS[locale]:
                    try:
                        status, text, _, _ = run(question, switch, locale=locale, memory=True)
                    except AssertionError:
                        if not asked:
                            raise
                        continue
                    if not asked:
                        assert status == 'completed' and text.count(lead(locale)) == 1, question
        assert bool(called) is asked, switch


def test_the_new_chain_is_not_given_it_when_masking_hides_the_kind():
    turned = []
    harness = host.HarnessDispatch(OldPlanning(), 'database', enabled=lambda scope: True, state=object(),
                                   mask=lambda text: '***')
    harness._turn = lambda run, text, original: turned.append(text)
    status, text, _, _ = run(CRISIS['zh'][0], FIRST, planning=harness)
    assert turned == [] and status == 'completed'
    assert_led(text, 'zh')


def test_the_answer_is_told_no_memory_changed_only_under_a_safety_lead():
    """Coordinator 1209: the worker marks the RUN a safety lead answers, which RealTools turns into a prompt rule."""
    for switch, want in ((dict(MEMORY), ([], [False])), (dict(MEMORY, **FIRST), ([True],))):
        seen = []
        class Seeing(Recording):
            def answer(self, worker, binding, inputs, **kwargs):
                seen.append(getattr(worker, 'lio_safety_first_run', None) == binding.run_id)
                yield from super().answer(worker, binding, inputs, **kwargs)
        run(CRISIS['zh'][0], switch, memory=True, tools=Seeing())
        assert seen in want, switch


def test_a_failing_mask_leaves_the_lead_to_the_worker():
    def broken(text):
        raise RuntimeError('mask')
    turned = []
    harness = host.HarnessDispatch(OldPlanning(), 'database', enabled=lambda scope: True, state=object(), mask=broken)
    harness._turn = lambda run, text, original: turned.append(text)
    status, text, _, _ = run(CRISIS['zh'][0], FIRST, planning=harness)
    assert turned == [] and status == 'completed'
    assert_led(text, 'zh')
