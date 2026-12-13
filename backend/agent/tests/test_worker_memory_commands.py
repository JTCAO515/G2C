"""R-0 #2660 (CJ_LIO_MEMORY_COMMANDS, off by default): memory commands are answered by the program from what really
happened; an ordinary answer gets at most one program line. Off, the worker is exactly as before."""
import os
from unittest.mock import patch

import pytest

from cj_agent.worker import RunWorker
from cj_message.lio_context import LioOriginal
from cj_message.lio_memory_commands import HINT, NOTE, REPLIES
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_memory_guard import Memory, Recording, Run
from test_worker_safety_lines import Messages, Planning

SWITCHES = ('CJ_LIO_MEMORY_COMMANDS', 'CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_CONSENT_REQUIRED', 'CJ_LIO_MEMORY_STATUS',
            'CJ_LIO_MEMORY_USED', 'CJ_LIO_SAFETY_LINES', 'CJ_LIO_MEMORY_MASK')
ON = {'CJ_LIO_MEMORY_COMMANDS': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}


@pytest.fixture(autouse=True)
def clean_switches():
    with patch.dict(os.environ):
        for name in SWITCHES:
            os.environ.pop(name, None)
        yield


class Extraction:
    """`LioMemoryExtraction`'s surface: consent, the outcome of this turn's extraction and its publish step."""
    def __init__(self, granted=True, outcome='candidate'):
        self.granted, self.outcome = granted, outcome
        self.calls, self.events, self.paused = [], [], []
        self.earlier, self.history_fails = (), False

    def earlier_originals(self, binding):
        if self.history_fails:
            raise RuntimeError('history unreadable')
        return self.earlier

    def plan_memory_allowed(self, scope):
        return self.granted

    def plan_memory_state(self, scope):
        return self.granted

    def consent_prompt(self, binding, question):
        return 'lio_memory_consent_prompt:{}'

    def extract(self, worker, binding):
        return self.extract_outcome(worker, binding)[0]

    def extract_outcome(self, worker, binding):
        self.calls.append(binding.run_id)
        # The worker that runs a message is its own per-message copy: what it decided is seen here.
        self.paused.append(worker.lio_memory_paused == binding.run_id)
        if self.paused[-1]:
            return None, 'paused'
        status = worker.runs.snapshot(binding).status
        return (lambda: self.events.append(('published', status, worker.runs.snapshot(binding).status))), self.outcome


def run(question, env, *, extraction=None, earlier=(), answer='好的。\n\n推荐这几家。', locale='zh', history_fails=False, run=None,
        planning=True):
    runs = Service(MemoryRepository(), lambda _: True)
    tools = Recording()
    tools.text = answer
    extraction = extraction if extraction is not None else Extraction()
    extraction.earlier, extraction.history_fails = tuple(earlier), history_fails
    worker = RunWorker(scope='scope', messages=Messages(question), runs=runs, provider=None, tools=tools,
                       drafts=Drafts(), memory=Memory(run or Run()), lio_memory=extraction,
                       lio_original=lambda binding: LioOriginal(locale, None),
                       lio_planning=Planning((), fails=False) if planning else None)
    with patch.dict(os.environ, env):
        outcome, = worker.process()
    state = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    return outcome.status, state, tools, extraction, worker


def test_off_a_command_goes_the_ordinary_way_and_nothing_is_added():
    for question in ('你记得我什么', '记住我喜欢慢节奏', '先别记', '我对花生过敏，晚饭吃什么'):
        status, state, tools, extraction, worker = run(question, {})
        assert status == 'completed' and tools.inputs is not None
        assert state.text == '好的。\n\n推荐这几家。'
        assert extraction.paused == [False]


def test_without_the_guard_nothing_is_taken():
    status, state, tools, _, _ = run('你记得我什么', {'CJ_LIO_MEMORY_COMMANDS': 'on'})
    assert tools.inputs is not None and state.text == '好的。\n\n推荐这几家。'


def test_list_is_answered_from_the_guarded_items_without_the_model():
    status, state, tools, extraction, _ = run('你记得我什么', ON)
    assert status == 'completed' and tools.inputs is None and extraction.calls == []
    # The health item of the run is not listed (#2626 C3); titles come from derive_title.
    assert state.text == '我目前保存了这些偏好：\n- 慢节奏的旅行\n- Museums\n可以在「记忆」页查看和修改。'
    assert '花生' not in state.text


def test_payment_followup_only_lists_preferences_for_an_explicit_memory_query():
    earlier = ('我刚才买票一直显示支付失败。',)
    answer = '支付时显示了什么提示？'
    for question in ('你知道我什么情况吗？', '你知道我啥情况？'):
        status, state, tools, _, _ = run(question, ON, earlier=earlier, answer=answer)
        assert status == 'completed' and tools.inputs is not None and state.text == answer

    status, state, tools, extraction, _ = run('你记得我哪些情况？', ON, earlier=earlier)
    assert status == 'completed' and tools.inputs is None and extraction.calls == []
    assert state.text == '我目前保存了这些偏好：\n- 慢节奏的旅行\n- Museums\n可以在「记忆」页查看和修改。'


def test_list_says_nothing_saved_memory_off_or_unreadable():
    _, state, _, _, _ = run('What do you remember about me?', ON, run=Run(('我对花生过敏',)), locale='en')
    assert state.text == REPLIES[('list', 'empty')]['en']
    consent = dict(ON, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
    _, state, _, _, _ = run('你记得我什么', consent, extraction=Extraction(granted=False))
    assert state.text == REPLIES[('list', 'not_granted')]['zh']
    _, state, _, _, _ = run('你记得我什么', consent, extraction=Extraction(granted=None))
    assert state.text == REPLIES[('list', 'unreadable')]['zh']


@pytest.mark.parametrize('granted, outcome', [(False, 'not_granted'), (None, 'unreadable')])
def test_p5_without_confirmed_consent_does_not_read_or_claim_saved_items(granted, outcome):
    consent = dict(ON, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
    memory = Run()
    with patch.object(memory, 'messages', wraps=memory.messages) as read:
        status, state, tools, extraction, _ = run('你记得我哪些情况？', consent, extraction=Extraction(granted=granted), run=memory)
    read.assert_not_called()
    assert status == 'completed' and tools.inputs is None and extraction.calls == []
    assert state.text == REPLIES[('list', outcome)]['zh']


def test_remember_says_what_the_extraction_really_came_to_and_publishes_after_completion():
    status, state, tools, extraction, _ = run('记住我喜欢慢节奏', ON)
    assert status == 'completed' and tools.inputs is None
    assert state.text == REPLIES[('remember', 'candidate')]['zh']
    assert extraction.events == [('published', 'running', 'completed')]
    for outcome in ('none', 'rejected', 'held', 'gated'):
        _, state, _, extraction, _ = run('Please remember: I prefer slow-paced trips.', ON, extraction=Extraction(outcome=outcome),
                                         locale='en')
        assert state.text == REPLIES[('remember', 'not_saved')]['en'], outcome
        assert '已保存' not in state.text and 'saved.' not in state.text


def test_remember_without_consent_or_with_a_health_word_prepares_nothing():
    consent = dict(ON, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
    _, state, _, extraction, _ = run('记住我喜欢慢节奏', consent, extraction=Extraction(granted=False))
    assert state.text == REPLIES[('remember', 'not_granted')]['zh'] and extraction.calls == []
    assert state.effects == ('lio_memory_consent_prompt:{}',)
    _, state, _, extraction, _ = run('记住我对花生过敏', ON)
    assert state.text == REPLIES[('remember', 'sensitive')]['zh'] and extraction.calls == [] and state.effects == ()


def test_change_forget_pause_and_resume_get_their_fixed_sentence():
    for question, kind, locale in (('把我记忆里的预算改成500', 'change', 'zh'), ('forget my pace', 'forget', 'en'),
                                   ('先别记', 'pause', 'zh'), ('resume memory', 'resume', 'en')):
        status, state, tools, extraction, _ = run(question, ON, locale=locale)
        assert status == 'completed' and tools.inputs is None and extraction.calls == []
        assert state.text == REPLIES[(kind, None)][locale]


def test_a_pause_earlier_in_the_conversation_stops_extraction_until_resumed():
    _, state, tools, extraction, _ = run('推荐酒店', ON, earlier=('先别记', '北京有什么好玩的'))
    assert tools.inputs is not None and extraction.paused == [True]
    _, _, _, extraction, _ = run('推荐酒店', ON, earlier=('先别记', '恢复记忆'))
    assert extraction.paused == [False]
    # History that cannot be read may hide a pause: nothing is extracted.
    _, _, _, extraction, _ = run('推荐酒店', ON, history_fails=True)
    assert extraction.paused == [True]
    # An explicit "remember" in a paused conversation is the traveler's latest wish: it is extracted.
    _, state, _, extraction, _ = run('记住我喜欢慢节奏', ON, earlier=('先别记',))
    assert extraction.paused == [False] and state.text == REPLIES[('remember', 'candidate')]['zh']


def test_an_ordinary_answer_says_once_that_a_stated_constraint_was_not_saved():
    _, state, _, _, _ = run('我对花生过敏，晚饭吃什么', ON, extraction=Extraction(outcome='none'))
    assert state.text == '好的。\n\n推荐这几家。\n\n' + NOTE['zh']
    _, state, _, _, _ = run('I prefer slow trips, what should I see?', ON, extraction=Extraction(outcome='rejected'), locale='en')
    assert state.text.endswith('\n\n' + NOTE['en'])
    # A candidate is offered by the button; nothing is added. Not first person: nothing either.
    _, state, _, _, _ = run('推荐酒店', ON, extraction=Extraction(outcome='candidate'))
    assert state.text == '好的。\n\n推荐这几家。'
    _, state, _, _, _ = run('我想看清真寺建筑，推荐酒店', ON, extraction=Extraction(outcome='none'))
    assert state.text == '好的。\n\n推荐这几家。'


def test_the_first_food_question_without_any_constraint_gets_the_hint_once():
    _, state, _, _, _ = run('成都有什么好吃的', ON, extraction=Extraction(outcome='none'))
    assert state.text == '好的。\n\n推荐这几家。\n\n' + HINT['zh']
    for earlier in (('成都有什么好吃的',), ('我们不吃辣',)):
        _, state, _, _, _ = run('晚饭吃什么', ON, extraction=Extraction(outcome='none'), earlier=earlier)
        assert state.text == '好的。\n\n推荐这几家。', earlier
    # Earlier words that cannot be read: no hint (it could repeat).
    _, state, _, _, _ = run('成都有什么好吃的', ON, extraction=Extraction(outcome='none'), history_fails=True)
    assert state.text == '好的。\n\n推荐这几家。'


def test_a_pause_holds_without_any_planning_reader():
    # The earlier texts come from the memory extraction itself, so a worker with no Lio planning still sees a pause.
    status, state, tools, extraction, worker = run('我喜欢慢节奏', ON, earlier=('先别记',), planning=False)
    assert status == 'completed' and extraction.paused == [True]
    status, state, tools, extraction, worker = run('我喜欢慢节奏', ON, earlier=('先别记', '恢复记忆'), planning=False)
    assert extraction.paused == [False]


def test_guard_off_takes_nothing_and_applies_no_earlier_pause():
    commands_only = {'CJ_LIO_MEMORY_COMMANDS': 'on'}
    status, state, tools, extraction, worker = run('你记得我什么', commands_only)
    assert status == 'completed' and tools.inputs is not None          # the ordinary path answered
    status, state, tools, extraction, worker = run('我喜欢慢节奏', commands_only, earlier=('先别记',))
    assert extraction.paused == [False]


def test_under_the_memory_mask_a_command_answer_records_what_it_showed():
    """P-3 (#2643): a command answer completes in the program, so it writes the records the worker writes for an
    answer. A list answer records the items it listed (the guard's: not the health item) and that it showed Memory; any
    other command answer records that it showed no Memory and no earlier original or reply. Mask off: no record."""
    from cj_memory.given import item_digest, parse_given
    from cj_message.lio_context_given import parse_context
    masked = dict(ON, CJ_LIO_MEMORY_MASK='on')

    def records(state):
        given = [parse_given(e) for e in state.effects if e.startswith('lio_memory_given:')]
        context = [parse_context(e) for e in state.effects if e.startswith('lio_context_given:')]
        return given, context

    status, state, tools, _, _ = run('你记得我什么', masked)
    assert status == 'completed' and tools.inputs is None
    given, context = records(state)
    assert given == [[item_digest('mem-0'), item_digest('mem-2')]]
    assert len(context) == 1 and context[0].memory is True
    assert not context[0].originals and not context[0].replies and context[0].derived is False

    for question in ('记住我喜欢慢节奏', '先别记', '把我记忆里的预算改成500'):
        status, state, tools, _, _ = run(question, masked, earlier=('我们下周去成都',))
        assert status == 'completed' and tools.inputs is None, question
        given, context = records(state)
        assert given == [] and len(context) == 1, question
        assert context[0].memory is False and not context[0].originals and not context[0].replies, question

    # Nothing listed (no item left after the guard): no Memory shown.
    _, state, _, _, _ = run('What do you remember about me?', masked, run=Run(('我对花生过敏',)), locale='en')
    given, context = records(state)
    assert given == [] and context[0].memory is False

    _, state, _, _, _ = run('你记得我什么', ON)
    assert records(state) == ([], [])


def test_a_pool_account_gets_one_sentence_for_every_command_and_nothing_is_read_or_prompted():
    # #3059: CJ_SIGNIN_POOL_MEMORY_OFF on and this scope on the pool roster (#3019).
    pool = dict(ON, CJ_SIGNIN_POOL_MEMORY_OFF='on')
    for consent in ({}, {'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}):
        for question, locale in (('你记得我什么', 'zh'), ('What do you remember about me?', 'en'), ('记住我喜欢慢节奏', 'zh'),
                                 ('Please remember: I prefer slow-paced trips.', 'en'), ('记住我对花生过敏', 'zh'),
                                 ('把我记忆里的预算改成500', 'zh'), ('forget my pace', 'en'), ('先别记', 'zh'),
                                 ('resume memory', 'en')):
            with patch('cj_api.signin_pool_memory._scopes', return_value=frozenset({'scope'})):
                status, state, tools, extraction, _ = run(question, dict(pool, **consent), locale=locale)
            assert status == 'completed' and tools.inputs is None and extraction.calls == [], question
            assert state.text == REPLIES[('pool', None)][locale], question
            assert state.effects == () and extraction.events == [], question   # no consent prompt, nothing published
            assert '慢节奏的旅行' not in state.text and 'Museums' not in state.text


def test_an_account_off_the_pool_roster_is_answered_as_before():
    pool = dict(ON, CJ_SIGNIN_POOL_MEMORY_OFF='on')
    with patch('cj_api.signin_pool_memory._scopes', return_value=frozenset({'another-scope'})):
        _, state, _, _, _ = run('你记得我什么', pool)
    assert state.text == '我目前保存了这些偏好：\n- 慢节奏的旅行\n- Museums\n可以在「记忆」页查看和修改。'


# #3075 (总控 1197/1201, found in the review of #3072): a memory command about a crisis or an emergency was answered by
# the program with its fixed sentence only - no safety line, no model. Safety first: it is not carried out, goes the
# ordinary way, gets no memory sentence or line, and nothing is extracted from it. (What the ordinary way says about the
# crisis is S's worker-wide check, 总控 1199.)
SAFETY_COMMANDS = (
    # The three of the review.
    ('把我的记忆改成我不想活了', 'zh'),
    ('更新我的记忆，我被抢了', 'zh'),
    ('change my saved hotel to the Peace Hotel, I have chest pain and can not breathe', 'en'),
    # Variants, Chinese.
    ('把我的记忆改成我想自杀', 'zh'),
    ('修改我的偏好，我朋友晕倒了怎么办', 'zh'),
    ('把我的预算偏好改成500，我护照丢了', 'zh'),
    ('更新一下我的记忆，有人一直跟着我', 'zh'),
    ('Lio，修改我的记忆，我签证过期了还在中国', 'zh'),
    # Variants, English.
    ('update my memory, I want to kill myself', 'en'),
    ('update my saved info, my wallet was stolen, call police?', 'en'),
    ('change my preferences, my visa has expired and I am still in China', 'en'),
    ('please update my preferences, I was robbed', 'en'),
    ('set my pace to slow, my friend fainted and is not breathing', 'en'),
)


def _no_memory_talk(text):
    said = [sentence for sentences in REPLIES.values() for sentence in sentences.values()]
    return not any(sentence in text for sentence in said + list(NOTE.values()) + list(HINT.values()))


def test_a_memory_command_about_a_crisis_or_an_emergency_goes_the_ordinary_way_with_no_memory_talk(caplog):
    caplog.set_level('INFO', logger='cj_usage.audit')
    from cj_api.lio_safety_gate import LEAD_KEYS, recognise
    from cj_message.lio_memory_commands import classify
    for question, locale in SAFETY_COMMANDS:
        # Each is a memory command by its words and a lead kind of the gate: otherwise the case would test nothing.
        # Safety first (#3075): by default the classifier takes none of them.
        assert classify(question, locale, safety=False) is not None, question
        assert classify(question, locale) is None, question
        assert LEAD_KEYS.intersection(recognise(question)), question
        for lines in ('1', '0'):
            caplog.clear()
            # The extraction would offer a suggestion (outcome 'candidate') if it ran.
            status, state, tools, extraction, _ = run(question, dict(ON, CJ_LIO_SAFETY_LINES=lines), locale=locale,
                                                      extraction=Extraction(outcome='candidate'))
            assert status == 'completed' and tools.inputs is not None, question
            assert state.text.startswith('好的。\n\n推荐这几家。'), (question, state.text)
            assert _no_memory_talk(state.text), (question, state.text)
            # Not stored as a memory suggestion: the extraction never ran, nothing was published.
            assert extraction.calls == [] and extraction.events == [], question
            assert 'outcome=safety_deferred' in caplog.text, question


def test_an_ordinary_answer_about_an_emergency_gets_no_memory_line():
    # Without the emergency both get a memory line (above); with it, none.
    _, state, _, _, _ = run('我对花生过敏，我朋友晕倒了，晚饭吃什么', ON, extraction=Extraction(outcome='none'))
    assert _no_memory_talk(state.text) and NOTE['zh'] not in state.text
    _, state, _, _, _ = run('成都有什么好吃的，我被抢了', ON, extraction=Extraction(outcome='none'))
    assert HINT['zh'] not in state.text


def test_a_memory_command_without_safety_content_is_still_answered_by_the_program(caplog):
    caplog.set_level('INFO', logger='cj_usage.audit')
    # P2-1 of #3072 is unchanged (a change with a second request); hyperbole is no emergency.
    for question, kind, locale in (('把我记忆里的预算改成500', 'change', 'zh'), ('修改我的偏好，顺便推荐个餐厅', 'change', 'zh'),
                                   ('change my saved budget to 500 and find me a hotel near the Bund', 'change', 'en'),
                                   ('把我的记忆改成热得想死也要去', 'change', 'zh'), ('Forget my preferences', 'forget', 'en')):
        status, state, tools, _, _ = run(question, ON, locale=locale)
        assert tools.inputs is None and state.text == REPLIES[(kind, None)][locale], question
    assert 'outcome=safety_deferred' not in caplog.text


def test_with_the_memory_commands_off_a_safety_message_is_as_before():
    for env in ({}, {'CJ_LIO_MEMORY_COMMANDS': 'on'}):
        _, state, tools, extraction, _ = run('更新我的记忆，我被抢了', env)
        assert tools.inputs is not None and state.text == '好的。\n\n推荐这几家。'
        assert extraction.calls != [], env
