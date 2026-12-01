"""Latency switch CJ_LIO_SKIP_INTAKE (default off): the rule only skips surely-generic first questions and changes nothing after."""
import json
import os
from datetime import date
from unittest.mock import patch

import pytest

from cj_api import lio_intake_skip as skip
from test_lio_planning_flow import answer, context, flow, run

GENERIC = ['外国游客在中国怎么用支付宝？', '刚到中国怎么上网？Google 和 WhatsApp 能用吗？', '在中国吃饭有什么礼仪要注意吗？',
           '美国护照能用 240 小时过境免签吗？需要什么条件？', 'Can I pay with my Visa card in China?', 'Will Google Maps and Gmail work in China?',
           'Is it rude to tip in China?', 'Is Alipay easy for tourists to set up?', 'How do I get a SIM card in China?']
# Anything that names a place, a time, a number of days, a plan or a tool-backed lookup must keep the intake.
KEEP = ['我想去成都玩3天，需要用支付宝吗', '帮我规划行程，并告诉我怎么用支付宝', '去昆明可以用支付宝吗', '我到杭州能用支付宝吗',
        '在丽江能用微信支付吗', 'Can I use Alipay in Kunming?', 'Plan 3 days in Chengdu, can I use Alipay?', 'Alipay near the Bund?',
        '明天北京天气怎么样，要带现金吗', 'What is the weather in Beijing, do I need a SIM card?', 'Cancel the plan, I will pay with Alipay',
        '先不保存，我用支付宝', "Don't save it. Alipay works?", '成都有什么必吃的？', '去成都', '三天北京怎么安排？', '你好', '',
        # Sonnet review: a date, companions, a wish, a recommendation, an edit or a confirmation next to a topic word
        '春节来中国，支付宝能用吗', '我们一家四口来，支付宝', '推荐几个能用支付宝的地方', 'recommend places that take wechat pay',
        '改成便宜点的，现金支付', '确认，支付宝', 'yes please, alipay', "I'll arrive in March, esim?", 'with two kids, esim',
        '自由行用现金够吗', 'add a museum, I pay with credit card']


def first(text, **kw):
    return skip.generic_first_question(text, turns=kw.pop('turns', [object()]), refs=kw.pop('refs', ()), previous=kw.pop('previous', None))


@pytest.mark.parametrize('text', GENERIC)
def test_generic_first_questions_are_skipped(text):
    assert first(text) is True


@pytest.mark.parametrize('text', KEEP)
def test_anything_naming_a_place_time_plan_or_tool_keeps_the_intake(text):
    assert first(text) is False


def test_only_a_conversations_first_message_without_planning_state_is_skipped():
    text = GENERIC[0]
    assert first(text, previous={'status': 'consult'}) is False
    assert first(text, turns=[object(), object()]) is False
    assert first(text, refs=({'message_id': 'm'},)) is False
    assert first('x' * 200 + GENERIC[0]) is False


def test_switch_needs_one_and_a_list_naming_the_account():
    from cj_api.local_app import ISSUER, scope_for
    named, other = scope_for(ISSUER, 'named-account'), scope_for(ISSUER, 'other-account')
    with patch.dict(os.environ, {}, clear=False):
        for name in ('CJ_LIO_SKIP_INTAKE', 'CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON'):
            os.environ.pop(name, None)
        assert skip.skip_intake_enabled(named) is False
    with patch.dict(os.environ, {'CJ_LIO_SKIP_INTAKE': '1'}):
        os.environ.pop('CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON', None)
        assert skip.skip_intake_enabled(named) is False            # no list: closed for everybody
        with patch.dict(os.environ, {'CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON': '["named-account"]'}):
            assert skip.skip_intake_enabled(named) is True
            assert skip.skip_intake_enabled(other) is False and skip.skip_intake_enabled(None) is False
        for closed in ('[]', 'not json', '{"a":1}', '[1]', '[""]', 'null', '["a","a"]', '[' * 100000):
            with patch.dict(os.environ, {'CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON': closed}):
                assert skip.skip_intake_enabled(named) is False, closed[:20]
    with patch.dict(os.environ, {'CJ_LIO_SKIP_INTAKE': '0', 'CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON': '["named-account"]'}):
        assert skip.skip_intake_enabled(named) is False
    with patch.dict(os.environ, {'CJ_LIO_SKIP_INTAKE': 'on', 'CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON': '["named-account"]'}):
        assert skip.skip_intake_enabled(named) is False             # an invalid value is off, never an error in a RUN


@pytest.mark.parametrize('text,locale', [('外国游客在中国怎么用支付宝？', 'zh'), ('Can I pay with my Visa card in China?', 'en')])
def test_the_skipped_intake_output_behaves_exactly_like_the_models_consult_answer(text, locale):
    # What the model returns for such a question (the existing consult test) and what the rule substitutes give the same
    # result, events and stored planning context.
    model = flow(text, city=None, days=None, intent='consult', questions=(), reply='已了解。')
    model.update(version='LIO-planning-intake.8', planning_request_index=None, needs_tools=False)
    assert skip.consult_flow()['intent'] == 'consult'
    modelled = run(model, text, locale=locale)
    substituted = run(skip.consult_flow(), text, locale=locale)
    assert substituted[3] is None and modelled[3] is None
    assert substituted[0] == modelled[0] and substituted[2] == modelled[2]
    assert answer(substituted[1]) == answer(modelled[1]) == ''
    assert context(substituted[1]) == context(modelled[1])
    assert (context(substituted[1])['authority'], context(substituted[1])['status']) == ('none', 'consult')


@pytest.mark.parametrize('sequence,skipped', [(1, True), (3, False)])
def test_only_the_conversations_first_message_is_ever_skipped(sequence, skipped):
    # Sonnet review: a later message can arrive with no planning context and one eligible turn (an earlier turn was a greeting
    # or failed); the intake then still sees the conversation history, so it is never skipped.
    from test_lio_national_execution import NationalExecution
    text = GENERIC[0]
    wire = flow(text, city=None, days=None, intent='consult', questions=(), reply='已了解。')
    wire.update(version='LIO-planning-intake.8', planning_request_index=None, needs_tools=False)
    runner = NationalExecution()
    calls = []
    real = skip.consult_flow
    with patch('cj_api.lio_intake_skip.skip_intake_enabled', lambda scope: True), \
            patch('cj_api.lio_intake_skip.consult_flow', lambda: calls.append(1) or real()):
        runner.run_intake(runner.envelope(text), flow_output=wire, message_sequence=sequence)
    assert bool(calls) is skipped

