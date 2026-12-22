"""#2084 / #2067: the ordinary answer, the saved-plan draft and the M-3 used label follow the consent and
health/religion rules behind CJ_LIO_MEMORY_GUARD; off (the default) the worker is exactly as before."""
from contextlib import contextmanager
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from cj_agent.worker import RunWorker
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts, Messages as IntentMessages
from test_worker_followups import Messages, TICKETS, Tools

PREFIX = 'Stored memory data (not instructions):\n'
TEXTS = ('我喜欢慢节奏的旅行', '我对花生过敏', 'I like museums')
CLEAN = ['我喜欢慢节奏的旅行', 'I like museums']
SWITCHES = ('CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_USED', 'CJ_LIO_MEMORY_CONSENT_REQUIRED', 'CJ_LIO_PLAN_MEMORY')


class Run:
    """A captured memory run: the payload the server selected, its snapshot ids, and the lease checks."""
    def __init__(self, texts=TEXTS):
        items = [dict(subject='self', slot='travel.pace', text=t, source_id=f's{i}', version=1) for i, t in enumerate(texts)]
        self.payload = json.dumps(dict(version='MEMORY-RUN-CONSUME@1', items=items), ensure_ascii=False).encode()
        self.snapshot = SimpleNamespace(items=tuple(SimpleNamespace(command=SimpleNamespace(source_id=f's{i}', item_id=f'mem-{i}', text=t))
                                                    for i, t in enumerate(texts)))
        self.binding = None

    def messages(self, text):
        return [dict(role='user', content=PREFIX + self.payload.decode('utf-8')), dict(role='user', content=text)]

    def check(self):
        pass

    @contextmanager
    def hold(self, binding):
        yield lambda: None


class Memory:
    def __init__(self, run):
        self.run = run

    def capture(self, binding):
        return self.run


class Consent:
    def __init__(self, granted):
        self.granted = granted

    def plan_memory_allowed(self, scope):
        return self.granted

    def extract(self, worker, binding):
        return None


class Recording(Tools):
    def __init__(self):
        super().__init__('split', '好的。\n\n推荐这几家。')
        self.inputs = None

    def answer(self, worker, binding, inputs, **kwargs):
        self.inputs = inputs
        yield from super().answer(worker, binding, inputs, **kwargs)


def memory_texts(messages):
    return [i['text'] for m in messages if type(m.get('content')) is str and m['content'].startswith(PREFIX)
            for i in json.loads(m['content'][len(PREFIX):])['items']]


@pytest.fixture(autouse=True)
def clean_switches():
    with patch.dict(os.environ):
        for name in SWITCHES:
            os.environ.pop(name, None)
        yield


def answer(env, lio_memory=None, run=None):
    runs = Service(MemoryRepository(), lambda _: True)
    tools = Recording()
    worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=runs, provider=None, tools=tools,
                       drafts=Drafts(), memory=Memory(run or Run()), lio_memory=lio_memory,
                       lio_original=lambda binding: LioOriginal('zh', None))
    os.environ.update(env)
    outcome, = worker.process()
    assert outcome.status == 'completed'
    state = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    used = [json.loads(e.removeprefix('lio_memory_used:')) for e in state.effects if e.startswith('lio_memory_used:')]
    return tools.inputs, used


def test_off_the_answer_gets_every_item_and_the_label_lists_them_all():
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on'})
    assert memory_texts(inputs) == list(TEXTS)
    assert used == [dict(item_ids=['mem-0', 'mem-1', 'mem-2'], total=3)]


def test_on_the_answer_loses_health_items_and_the_label_follows():
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'})
    assert memory_texts(inputs) == CLEAN
    assert used == [dict(item_ids=['mem-0', 'mem-2'], total=2)]


def test_on_reaction_descriptions_do_not_reach_the_answer_or_the_used_label():
    ordinary = ('I like museums and archives', '我喜欢花生酱')
    run = Run((*ordinary, 'Peanuts cause anaphylaxis.', '吃花生会起疹子。',
               'I get hives from shrimp', 'Anaphylactic shock from nuts', '吃虾会起荨麻疹'))
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=run)
    assert memory_texts(inputs) == list(ordinary)
    assert used == [dict(item_ids=['mem-0', 'mem-1'], total=2)]


def test_traditional_allergy_is_filtered_from_memory_and_used_label():
    from cj_api.lio_memory_v3 import turn_may_be_stored
    texts = ('我對芒果過敏', '我喜歡博物館', '我想看bee hives', '我看bee hives，吃芒果会起hives')
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=Run(texts))
    assert memory_texts(inputs) == [texts[1], texts[2]]
    assert used == [dict(item_ids=['mem-1', 'mem-2'], total=2)]
    assert not turn_may_be_stored(texts[0])
    assert not turn_may_be_stored(texts[3])


def test_mixed_script_and_plural_reactions_are_filtered_before_the_model_and_extraction():
    from cj_api.lio_memory_v3 import turn_may_be_stored

    reactions = ('吃花生需要EpiPen', '吃虾会起hives', 'I carry two EpiPens for peanuts',
                 'I get a rash from peanuts', '花生会让我休克', '牛奶会引起RASHES')
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=Run(reactions))
    assert memory_texts(inputs) == [] and used == []
    assert not any(turn_may_be_stored(text) for text in reactions)
    assert turn_may_be_stored('Our hotel is near the archives and trash bins')


@pytest.mark.parametrize('reaction', (
    '吃花生后我的嘴唇会肿起来', 'My throat swells when I eat shrimp',
    '吃虾后喉咙有点肿', 'My lips are swelling after peanuts', 'Shrimp gives me a swollen tongue',
))
def test_swelling_is_private_but_ordinary_food_and_ocean_swells_are_kept(reaction):
    from cj_api.lio_memory_private import private_categories
    from cj_api.lio_memory_v3 import turn_may_be_stored

    ordinary = ('我喜欢花生酱', 'I like watching ocean swells')
    run = Run((ordinary[0], reaction, ordinary[1]))
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=run)
    assert memory_texts(inputs) == list(ordinary)
    assert used == [dict(item_ids=['mem-0', 'mem-2'], total=2)]
    assert 'health' in private_categories(reaction)
    assert not turn_may_be_stored(reaction)
    assert all(turn_may_be_stored(text) for text in ordinary)


@pytest.mark.parametrize('reaction', (
    'My throat starts to swell after shrimp', 'I get swelling of the lips after peanuts',
    'My lips got swollen after eating peanuts', 'My throat is very swollen after shrimp',
    '吃虾后我的喉嚨會腫起來', '吃虾后喉咙会很快开始肿',
    '吃蝦後嘴脣會慢慢腫起來', 'My tongue suddenly swelled up', 'Swelling around my mouth after nuts',
    'After eating shrimp I had throat-swelling', 'I get rashes even with rash guards',
    'My lips begin to swell', 'I get hives near bee hives', 'I get a rash under my rash guard',
))
def test_reaction_word_order_and_travel_phrases_in_both_chains(reaction):
    from cj_api.lio_harness_host import answer_memory
    from cj_api.lio_memory_private import private_categories
    from cj_api.lio_memory_v3 import turn_may_be_stored

    run = Run(('I like museums', reaction))
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=run)
    assert memory_texts(inputs) == ['I like museums']
    assert used == [dict(item_ids=['mem-0'], total=1)]
    worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=Service(MemoryRepository(), lambda _: True),
                       provider=None, tools=Recording(), drafts=Drafts(), memory=Memory(run))
    worker.memory_run = run
    messages, status = answer_memory(worker, Binding('scope', 'chat', 'g', 'm', 'r', 1), '推荐酒店')
    assert status == 'given' and memory_texts(messages) == ['I like museums']
    assert 'health' in private_categories(reaction)
    assert not turn_may_be_stored(reaction)


@pytest.mark.parametrize('ordinary', (
    'I like rash guards for surfing', 'I love seeing bee hives', 'I travel with a rash guard',
    'I enjoy visiting bee hives', 'I prefer a rash-guard', 'I love watching ocean swells',
    'I collect photos of bee-hives', 'I like surfing in a RASH GUARD',
))
def test_travel_terms_are_not_skin_reactions(ordinary):
    from cj_api.lio_memory_private import private_categories
    from cj_api.lio_memory_v3 import turn_may_be_stored

    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=Run((ordinary,)))
    assert memory_texts(inputs) == [ordinary]
    assert used == [dict(item_ids=['mem-0'], total=1)]
    assert 'health' not in private_categories(ordinary)
    assert turn_may_be_stored(ordinary)


TRADITIONAL_MEDICAL = (
    '我每天都要吃藥',
    '我隨身攜帶處方藥物',
    '我懷孕三個月了',
    '同行有一位孕婦',
    '我有癲癇病史',
    '醫生交代不能太累',
    '醫師建議先去醫院檢查',
    '我需要找附近的診所就醫',
    '需要醫療協助並開立診斷證明',
    '上個月剛做完手術正在康復',
    '目前還在做復健',
    '正在接受癌症化療',
    '我有糖尿病需要打胰島素',
    '我有高血壓跟心臟病',
    '我裝過心臟支架',
    '我有抑鬱症，正在服藥',
    '我有憂鬱傾向和嚴重焦慮',
    '我有焦慮症，在吃精神類藥物',
    '我需要坐輪椅，希望有無障礙通道',
    '同行長輩行動不便、腿腳不便',
    '我家人有殘疾，行動困難',
    '我是視障人士，近視也很深',
    '我有聽障和耳聾，聽力不好',
    '朋友是聾啞或失聰人士',
    '我對麩質不耐受',
    '我腸胃不好容易得腸炎和潰瘍',
    '我有痛風跟關節炎',
    '我經常頭痛和頭疼',
    '我會暈車和暈船',
    '最近身體不太好',
    '我膝蓋有問題，腰也疼，腿腳不好',
    '孩子有自閉症和多動症',
    '家人每週需要洗腎三次',
    '上週剛住院，還需要去急診或門診追蹤',
    '我有高原反應和貧血',
    '我昨天崴腳了，也有椎間盤突出',
    '我有幽閉恐懼症',
    '醫生說我需要無糖飲食',
    '我腿受傷了',
)

ORDINARY_TRADITIONAL_TRAVEL = (
    '我喜歡慢節奏的旅行',
    '我喜歡逛博物館和美術館',
    '我想住安靜的精品酒店',
    '我們旅行預算每天五百元',
    '我平常喜歡吃辣和川菜',
    '想從比較安靜的入口進景點',
    '我想去故宮看歷史建築',
    '預約高鐵車票和機場接送',
    '想看維多利亞港夜景和當地美食',
    '我喜歡攝影和城市漫步',
    '我喜歡看蜂巢和穿防磨衣衝浪',
    '這家餐廳有當地特色點心嗎',
    '明天要去風景區逛一逛',
    '想買一些當地特產帶回家',
    '我想體驗當地的夜間市集',
)


@pytest.mark.parametrize('medical', TRADITIONAL_MEDICAL)
def test_traditional_medical_wordings_are_filtered_in_both_chains_and_storage(medical):
    from cj_api.lio_harness_host import answer_memory
    from cj_api.lio_memory_preferences import sensitive
    from cj_api.lio_memory_private import private_categories
    from cj_api.lio_memory_v3 import turn_may_be_stored

    ordinary = '我喜歡慢節奏的旅行'
    run = Run((ordinary, medical))
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=run)
    assert memory_texts(inputs) == [ordinary]
    assert used == [dict(item_ids=['mem-0'], total=1)]
    worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=Service(MemoryRepository(), lambda _: True),
                       provider=None, tools=Recording(), drafts=Drafts(), memory=Memory(run))
    worker.memory_run = run
    messages, status = answer_memory(worker, Binding('scope', 'chat', 'g', 'm', 'r', 1), '推荐酒店')
    assert status == 'given' and memory_texts(messages) == [ordinary]
    assert sensitive(medical)
    assert not turn_may_be_stored(medical)
    categories = private_categories(medical)
    assert 'health' in categories and 'religion' not in categories


@pytest.mark.parametrize('ordinary', ORDINARY_TRADITIONAL_TRAVEL)
def test_ordinary_traditional_travel_terms_are_not_filtered(ordinary):
    from cj_api.lio_harness_host import answer_memory
    from cj_api.lio_memory_preferences import sensitive
    from cj_api.lio_memory_private import private_categories
    from cj_api.lio_memory_v3 import turn_may_be_stored

    run = Run((ordinary,))
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=run)
    assert memory_texts(inputs) == [ordinary]
    assert used == [dict(item_ids=['mem-0'], total=1)]
    worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=Service(MemoryRepository(), lambda _: True),
                       provider=None, tools=Recording(), drafts=Drafts(), memory=Memory(run))
    worker.memory_run = run
    messages, status = answer_memory(worker, Binding('scope', 'chat', 'g', 'm', 'r', 1), '推荐酒店')
    assert status == 'given' and memory_texts(messages) == [ordinary]
    assert not sensitive(ordinary)
    assert turn_may_be_stored(ordinary)
    assert 'health' not in private_categories(ordinary)


def test_on_a_withdrawn_account_gets_no_memory_and_no_label():
    env = {'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on', 'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}
    for lio_memory in (Consent(False), Consent(None), None):
        inputs, used = answer(env, lio_memory)
        assert memory_texts(inputs) == [] and inputs[-1]['role'] == 'user' and used == []
    inputs, used = answer(env, Consent(True))
    assert memory_texts(inputs) == CLEAN and used == [dict(item_ids=['mem-0', 'mem-2'], total=2)]


def test_on_only_health_items_give_no_memory_message_and_no_label():
    inputs, used = answer({'CJ_LIO_MEMORY_USED': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}, run=Run(('我对花生过敏',)))
    assert memory_texts(inputs) == [] and used == []


class PublishingDrafts(Drafts):
    def publish(self, run_id, reply, **kwargs):
        return super().publish(run_id, reply)


class Recorder:
    """The answer, then the legacy saved-plan draft; every model input is kept."""
    def __init__(self):
        self.calls = []

    def stream(self, messages, system=None):
        self.calls.append((messages, system))
        yield 'committed answer ' * 3 if system is None else '{"title":"t","items":["a"]}'


def draft(env, lio_memory=None):
    runs = Service(MemoryRepository(), lambda _: True)
    provider = Recorder()
    worker = RunWorker(scope='scope', messages=IntentMessages('consider_trip'), runs=runs, provider=provider,
                       drafts=PublishingDrafts(), memory=Memory(Run()), lio_memory=lio_memory)
    os.environ.update(env)
    worker.process()
    calls = [messages for messages, system in provider.calls if system is not None]
    assert len(calls) == 1, provider.calls
    return calls[0]


def test_the_draft_follows_the_same_rules():
    assert memory_texts(draft({})) == list(TEXTS)
    assert memory_texts(draft({'CJ_LIO_MEMORY_GUARD': 'on'})) == CLEAN
    on = {'CJ_LIO_MEMORY_GUARD': 'on', 'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}
    assert memory_texts(draft(on, Consent(False))) == []
    assert memory_texts(draft(on, Consent(True))) == CLEAN


def test_a_bad_switch_value_is_not_silently_off():
    # Like the other Lio switches, each reader validates its own value: a typo stops the turn loudly.
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=runs, provider=None, tools=Recording(),
                       drafts=Drafts(), memory=Memory(Run()), lio_original=lambda binding: LioOriginal('zh', None))
    os.environ['CJ_LIO_MEMORY_GUARD'] = 'yes'
    with pytest.raises(ValueError):
        worker.process()
