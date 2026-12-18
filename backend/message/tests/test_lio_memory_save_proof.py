"""#2626 Part 2: a passive "X is saved" sentence is judged against the saved items the same RUN was given."""
import json
import os
import time
from unittest.mock import patch

import pytest

from cj_message import lio_memory_save_proof as proof

HOTEL = ('I like boutique hotels',)
BOTH = ('I like boutique hotels', 'I like museums')
ZH_HOTEL = ('我喜欢精品酒店',)
ZH_BOTH = ('我喜欢精品酒店', '我喜欢博物馆')


@pytest.mark.parametrize('text,before,after', [
    ('Your museum preference is now saved.', HOTEL, BOTH),
    ('Your museum preference has been saved.', HOTEL, BOTH),
    ('Museums has been added to your preferences.', HOTEL, BOTH),
    ('likes museums is now on your saved preferences', HOTEL, BOTH),
    ('已将喜欢博物馆添加到你的偏好中。', ZH_HOTEL, ZH_BOTH),
    ('博物馆已经保存到你的偏好里了。', ZH_HOTEL, ZH_BOTH),
    ('博物馆偏好现在已保存。', ZH_HOTEL, ZH_BOTH),
])
def test_the_same_sentence_is_unproved_before_the_save_and_kept_after_it(text, before, after):
    assert proof.unproved(text, before) == [0]
    assert proof.unproved(text, ()) == [0]
    assert proof.unproved(text, after) == []


@pytest.mark.parametrize('text', [
    'Is your museum preference saved?',
    'Your museum preference is not saved.',
    'Once your museum preference is saved, I will use it.',
    'If you tap Remember, your museum preference is saved.',
    'No preferences are saved yet.',
    'I saved you a seat at the museum.',
    'The museum has been added to day two.',
    'Your booking is saved on the airline site.',
    'Your Beijing itinerary has been saved to your profile.',
    '博物馆偏好还没保存。',
    '博物馆偏好已经保存了吗？',
    '如果博物馆偏好已保存，我会照着排。',
    '故宫已加到第一天。',
    '目前没有保存的偏好。',
    "I'll go with that in this chat.",
    '这次对话我会照这个来。',
])
def test_what_is_not_an_affirmative_saved_claim_is_left_alone(text):
    assert proof.unproved(text, ()) == []


def test_a_claim_that_names_nothing_needs_only_that_something_is_saved():
    assert proof.unproved('Your preference is saved.', HOTEL) == []
    assert proof.unproved('Your preference is saved.', ()) == [0]


def test_words_in_another_script_are_not_compared():
    assert proof.unproved('博物馆偏好现在已保存。', HOTEL) == []
    assert proof.unproved('Your museum preference is now saved.', ZH_HOTEL) == []


def test_only_the_named_sentences_are_replaced():
    text = 'Sure. Your museum preference is now saved. Your hotels preference is saved. Try the Capital Museum.'
    assert proof.unproved(text, HOTEL) == [1]
    shown = proof.without_unproved(text, proof.EFFECT + '1', False)
    assert shown == "Sure. I'll go with that in this chat. Your hotels preference is saved. Try the Capital Museum."


def test_several_claims_become_one_fixed_sentence():
    text = '博物馆偏好现在已保存。\n公园偏好已记下。\n推荐首都博物馆。'
    found = proof.unproved(text, ZH_HOTEL)
    assert len(found) == 2
    shown = proof.without_unproved(text, proof.EFFECT + ','.join(map(str, found)), True)
    assert shown.count('这次对话我会照这个来') == 1 and '已' not in shown and '推荐首都博物馆。' in shown


@pytest.mark.parametrize('body', ['', 'x', '1,', '-1', '1;2', '１'])
def test_a_malformed_effect_changes_nothing(body):
    text = 'Sure. Your museum preference is now saved.'
    assert proof.without_unproved(text, proof.EFFECT + body, False) == text


def test_the_effect_needs_the_switch_and_a_status_that_says_what_is_saved():
    text = 'Your museum preference is now saved.'
    with patch.dict(os.environ):
        os.environ.pop('CJ_LIO_MEMORY_SAVE_PROOF', None)
        assert proof.unproved_effect(text, 'saved', HOTEL) is None
        os.environ['CJ_LIO_MEMORY_SAVE_PROOF'] = 'yes'
        assert proof.unproved_effect(text, 'saved', HOTEL) is None
        os.environ['CJ_LIO_MEMORY_SAVE_PROOF'] = 'on'
        assert proof.unproved_effect(text, 'saved', HOTEL) == proof.EFFECT + '0'
        assert proof.unproved_effect(text, 'empty', ()) == proof.EFFECT + '0'
        assert proof.unproved_effect(text, 'saved', BOTH) is None
        for status in ('unavailable', 'not_granted', None):
            assert proof.unproved_effect(text, status, ()) is None
        assert proof.unproved_effect(text, 'saved', None) is None


@pytest.mark.parametrize('text', [
    'your' + ' ' * 10000 + 'x', 'your' + ' \u3000\t' * 3500 + 'x', 'is' + ' ' * 10000 + 'x',
    'your ' + 'preference ' * 1000, '已将' * 4000, '偏好' * 5000,
])
def test_long_runs_of_blanks_or_repeats_are_judged_quickly(text):
    began = time.perf_counter()
    proof.unproved(text, HOTEL)
    assert time.perf_counter() - began < 0.5


def test_the_effect_holds_positions_only():
    with patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}):
        record = proof.unproved_effect('Sure. Your museum preference is now saved.', 'saved', HOTEL)
    assert record == 'lio_memory_save_unproved.1:1'


def test_saved_texts_come_from_the_messages_the_answer_is_given():
    from cj_message.lio_plan_memory import MEMORY_PREFIX
    def messages(payload):
        return [dict(role='user', content=MEMORY_PREFIX + payload), dict(role='user', content='hi')]
    assert proof.saved_texts(messages(json.dumps(dict(items=[dict(text='I like museums')])))) == ('I like museums',)
    assert proof.saved_texts([dict(role='user', content='hi')]) == ()
    assert proof.saved_texts(messages('{broken')) is None


@pytest.mark.parametrize('status', ['not_granted', 'unavailable', None])
def test_missing_evidence_never_reads_denied_items_or_asserts_a_save(monkeypatch, status):
    class Denied:
        def __bool__(self):
            pytest.fail('denied items consulted')

    for key in ('CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_SAVE_PROOF'):
        monkeypatch.setenv(key, 'on')
    for text in ('Your museum preference is recorded.', '博物馆偏好已记录。', 'I can see your saved preferences.',
                 '我已读取你的偏好。', 'Your preference for museums has been saved.'):
        effect = proof.unproved_effect(text, status, Denied())
        assert effect == proof.EFFECT + '0'
        assert text not in proof.without_unproved(text, effect, not text.isascii())
    for text in ('I cannot read your preferences.', 'Memory is not turned on.', '你还未开启记忆。',
                 'Your trip is saved.', 'Your booking is saved on the airline site.', '我读不到你的偏好。',
                 'Your museum preference is not saved.', 'Have you saved my preference?'):
        assert proof.unproved_effect(text, status, Denied()) is None
    monkeypatch.setenv('CJ_LIO_MEMORY_GUARD', 'off')
    assert proof.unproved_effect('博物馆偏好已记录。', status, Denied()) is None


def test_readback_uses_the_answer_evidence_only(monkeypatch):
    for key in ('CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_SAVE_PROOF'):
        monkeypatch.setenv(key, 'on')
    for text in ('Your museum preference is recorded.', 'I can see your saved museum preference.'):
        assert proof.unproved_effect(text, 'saved', BOTH) is None
        assert proof.unproved_effect(text, 'saved', HOTEL) == proof.EFFECT + '0'
        assert proof.unproved_effect(text, 'saved', None) == proof.EFFECT + '0'
    for text in ('They wrote “Your museum preference is recorded.”', '原话是「博物馆偏好已记录。」'):
        effect = proof.unproved_effect(text, 'not_granted', None)
        assert proof.without_unproved(text, effect, False) == text
    reply = '博物馆偏好已记录。'
    effect = proof.unproved_effect(reply, 'not_granted', None)
    assert proof.without_unproved(reply, effect, True, question='Translate: Your museum preference is recorded.') == reply


def test_only_one_genuine_item_can_support_the_named_preference():
    assert proof.unproved('Your quiet museum preference is saved.', ('I prefer quiet hotels', 'I like museums')) == [0]
    assert proof.unproved('Your quiet museum preference is saved.', ('I like quiet museums',)) == []
    assert proof.unproved('已将喜欢安静的博物馆添加到你的偏好中。', ('我喜欢安静的酒店', '我喜欢博物馆')) == [0]


def test_an_explicit_negative_preference_is_not_a_denial_of_saving():
    assert proof.unproved('不吃辣的偏好已保存。', ()) == [0]
    assert proof.unproved('不吃辣的偏好还没有保存。', ()) == []
    assert proof.unproved('不吃辣的偏好已保存。', ('我不吃辣',)) == []


def test_readback_checks_the_target_after_preference_and_not_only_a_prefix():
    read = 'I can see your saved preference for museums.'
    assert proof.unproved(read, HOTEL) == [0]
    assert proof.unproved(read, BOTH) == []
    assert proof.unproved('Your train preference is saved.', ('I enjoy training',)) == [0]
