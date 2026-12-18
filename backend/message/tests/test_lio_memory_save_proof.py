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


@pytest.mark.parametrize('text', [
    'Your park preference is now saved, and I will suggest a park.',
    'Your park preference is now saved and I will suggest a park.',
    'Your park preference is saved and will guide recommendations.',
    'Your park preference is saved — I will plan around it.',
    'Your hotel preference is saved and your park preference is also saved.',
    '酒店偏好已保存，公园偏好也已保存。',
    'If you tap Remember your hotel preference is saved; your park preference is saved.',
    '博物馆偏好已保存，我以后会按这个推荐。',
    'Your hotel preference is now saved, and your park preference is now saved.',
    'Your hotel preference is saved and your park preference is recorded.',
    'Your hotel preference is saved; your park preference is saved.',
    '酒店偏好已保存，博物馆偏好已保存。',
    '酒店偏好已保存，而且博物馆偏好已保存。',
    'Your hotel preference is saved, but your park preference is saved too.',
    'Your hotel preference is not saved, but your park preference is saved.',
    'Your hotel preference is saved, 博物馆偏好已保存。',
])
def test_check_each_clause_but_record_the_original_sentence_once(text):
    assert proof.unproved('OK. ' + text + ' Next.', (*HOTEL, *ZH_HOTEL)) == [1]


@pytest.mark.parametrize('text', [
    'Your hotel preference is saved, and your museum preference is saved.',
    'Your hotel preference is saved, and your park preference is not saved.',
    'Your hotel preference is saved, and I will suggest a hotel.',
    '酒店偏好已保存，我以后会按这个推荐。',
    'If you tap Remember, your park preference is saved.',
    'Once you confirm, your park preference is saved.',
    'Your park preference is saved, if you tap Remember.',
    '如果你点击记住，公园偏好就会保存。',
    '如果点击记住，公园偏好已保存。',
])
def test_supported_and_qualified_clauses_are_not_claims_about_another_item(text):
    assert proof.unproved(text, (*BOTH, *ZH_HOTEL)) == []


@pytest.mark.parametrize('positive,negative,yes,no', [
    ('已将喜欢博物馆添加到你的偏好中。', '已将不喜欢博物馆添加到你的偏好中。', '我喜欢博物馆', '我不喜欢博物馆'),
    ('吃辣的偏好已保存。', '不吃辣的偏好已保存。', '我吃辣', '我不吃辣'),
    ('Your preference for museums is saved.', 'Your preference for avoiding museums is saved.',
     'I like museums', 'I avoid museums'),
    ('Your museum preference is saved.', "Your preference for not visiting museums is saved.",
     'I enjoy museums', 'I do not visit museums'),
])
def test_negative_and_positive_preferences_do_not_prove_each_other(positive, negative, yes, no):
    for text, same, opposite in ((positive, yes, no), (negative, no, yes)):
        assert proof.unproved(text, (same,)) == []
        assert proof.unproved(text, (opposite,)) == [0]
        assert proof.unproved(text, ()) == [0]


@pytest.mark.parametrize('text', [
    'I can see your preferences list is empty.',
    'I can see your saved preference list is empty.',
    '我看到你的偏好列表是空的。',
    '我看到你的已保存的偏好列表为空。',
])
def test_only_confirmed_empty_can_support_an_empty_list(monkeypatch, text):
    for key in ('CJ_LIO_MEMORY_SAVE_PROOF', 'CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_GUARD'):
        monkeypatch.setenv(key, 'on')
    assert proof.unproved_effect(text, 'empty', None) is None
    for status in ('saved', 'unavailable', 'not_granted', None):
        assert proof.unproved_effect(text, status, HOTEL) == proof.EFFECT + '0'
    assert proof.unproved_effect('I can see your preferences list is empty, but your park preference is saved.',
                                 'empty', ()) == proof.EFFECT + '0'
    monkeypatch.setenv('CJ_LIO_MEMORY_SAVE_PROOF', 'off')
    assert proof.unproved_effect(text, 'saved', HOTEL) is None


def test_a_negative_about_another_topic_does_not_reverse_the_matching_preference():
    stored = ('I like museums, but I avoid crowded parks.', '我喜欢酒店，但不喜欢博物馆。')
    assert proof.unproved('Your museum preference is saved.', stored) == []
    assert proof.unproved('已将喜欢酒店添加到你的偏好中。', stored) == []
    assert proof.unproved('Your preference for parks is saved.', stored) == [0]
    assert proof.unproved('已将喜欢博物馆添加到你的偏好中。', stored) == [0]


def test_multiple_claims_keep_original_effect_position_and_internal_data_guard(monkeypatch):
    for key in ('CJ_LIO_MEMORY_SAVE_PROOF', 'CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_GUARD'):
        monkeypatch.setenv(key, 'on')
    text = 'Start. Your hotel preference is saved, and your park preference is saved. End.'
    effect = proof.unproved_effect(text, 'saved', HOTEL)
    assert effect == proof.EFFECT + '1'
    assert proof.without_unproved(text, effect, False) == "Start. I'll go with that in this chat. End."
    internal = text.replace('park', 'run_id park')
    assert proof.without_unproved(internal, effect, False) == internal


@pytest.mark.parametrize('text', [
    'Your park preference is now saved and recommendations will reflect it.',
    "Your park preference is saved and won't be forgotten.",
    'Your park preference is now saved for when you visit Beijing.',
    'Your park preference is now saved so that future plans will include parks.',
    'Your park preference is saved until you remove it.',
    'Your park preference is saved after all.',
    'Your park preference is saved, if you want to change it, just tell me.',
    "Your park preference is saved, and if you like I'll suggest parks.",
    '我已将公园添加到你的偏好中以便以后推荐。',
    '公园偏好已保存不用再说。',
    '公园偏好已保存，如果你想改可以告诉我。',
])
def test_words_after_a_claim_do_not_let_it_escape(monkeypatch, text):
    for key in ('CJ_LIO_MEMORY_SAVE_PROOF', 'CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_GUARD'):
        monkeypatch.setenv(key, 'on')
    assert proof.unproved_effect(text, 'not_granted', None) == proof.EFFECT + '0'
    assert proof.unproved(text, (*HOTEL, *ZH_HOTEL)) == [0]


@pytest.mark.parametrize('text', [
    'Sure, if you tap Remember, your park preference is saved.',
    'OK, after you tap Remember, your park preference is saved.',
    'Once you tap Remember and your park preference is saved, I can suggest parks.',
    "If you'd like, tap Remember so your park preference is saved.",
    'Tap Remember so your park preference is saved.',
    'Tap Remember and your park preference is saved.',
    'Your park preference is saved once you tap Remember.',
    'Your park preference is saved when you tap Remember.',
    'Your park preference is saved, right?',
    "Your park preference is saved, isn't it?",
    '你点了“记住”之后，公园偏好已保存。',
    '好的，你点了记住之后，公园偏好已保存。',
    '好的，如果你点击记住，公园偏好已保存。',
    '公园偏好已保存，对吗？',
    '公园偏好已保存，是吗？',
])
def test_a_condition_or_question_governs_the_whole_statement(text):
    assert proof.unproved(text, ()) == []


@pytest.mark.parametrize('text', [
    'I checked your saved preferences, and the list is empty.',
    "I've checked your memory: it's empty.",
    '我查到你的偏好，目前是空的。',
])
def test_reading_an_empty_list_is_true_only_when_the_list_is_empty(text):
    assert proof.unproved(text, (), known_empty=True) == []
    assert proof.unproved(text, HOTEL if text.isascii() else ZH_HOTEL) == [0]
    assert proof.unproved('Your preference is saved.', (), known_empty=True) == [0]


@pytest.mark.parametrize('stored,text', [
    ("I love museums but don't like crowds", 'Your museum preference is saved.'),
    ('I love museums but do not like crowds', 'Your museum preference is saved.'),
    ("I don't like crowds but love museums", 'Your museum preference is saved.'),
    ("I love museums but don't like crowds", 'Your preference for avoiding crowds is saved.'),
    ('我喜欢博物馆不喜欢人多', '博物馆偏好已保存。'),
    ('When traveling, I prefer quiet hotels', 'Your hotel preference is saved.'),
    ('When traveling I prefer quiet hotels', 'Your hotel preference is saved.'),
    ('If it rains, I like museums', 'Your museum preference is saved.'),
    ('Once a week I like museums', 'Your museum preference is saved.'),
    ('如果下雨，我喜欢博物馆', '博物馆偏好已保存。'),
    ('只有安静的酒店我才住', '酒店偏好已保存。'),
])
def test_each_word_of_a_saved_item_keeps_its_own_sign_and_conditions_stay_evidence(stored, text):
    assert proof.unproved(text, (stored,)) == []


def test_a_mixed_item_does_not_prove_the_opposite_sign():
    assert proof.unproved('Your preference for avoiding museums is saved.', ("I love museums but don't like crowds",)) == [0]
    assert proof.unproved('Your museum preference is saved.', ("I'm not a fan of museums",)) == [0]


@pytest.mark.parametrize('text', [
    'No need to tap Remember — your park preference is already saved.',
    "You don't need to tap Remember, your park preference is already saved.",
    '不用再点记住了，公园偏好已经保存。',
    '不用点记住，我已将公园添加到你的偏好中。',
    '无需点击记住，公园偏好已保存。',
    "Don't worry your park preference is saved.",
    'Nothing else needed: your park preference is saved.',
    'Your park preference is saved, want me to plan a park day?',
    'Got it, your park preference is now saved — anything else?',
    '公园偏好已保存，要我帮你安排公园行程吗？',
    '我已将公园添加到你的偏好中，还需要别的吗？',
    '你告诉我之后，公园偏好已保存。',
    '好，以后就按这个来，公园偏好已经保存。',
    'After you mentioned it, your park preference is now saved.',
    'When you told me you love parks, I noted it — your park preference is now saved.',
    'Your park preference is now saved and parks will be suggested whenever you plan a day.',
    'Your park preference is now saved for next time if you come back.',
    'Your park preference is saved so when you visit Beijing I can suggest parks.',
])
def test_reassurance_a_follow_up_question_or_past_time_does_not_hide_a_claim(text):
    assert proof.unproved(text, ()) == [0]
    assert proof.unproved(text, (), known_empty=True) == [0]


@pytest.mark.parametrize('text', [
    'Just tap Remember: your park preference is saved.',
    'Your park preference is saved provided you tap Remember.',
    'Your park preference is saved, but only after you tap Remember.',
    '公园偏好已保存，前提是你点了记住。',
    'Tap Remember, then your park preference is saved.',
    '点完记住，公园偏好已保存。',
    'After tapping Remember, your park preference is saved.',
    '确认之后，公园偏好已保存。',
])
def test_the_save_action_as_a_condition_is_not_a_claim(text):
    assert proof.unproved(text, ()) == []


def test_softened_and_listed_negatives_keep_their_sign():
    assert proof.unproved('Your museum preference is saved.', ("I don't really like museums",)) == [0]
    assert proof.unproved('博物馆偏好已保存。', ('我不是很喜欢博物馆',)) == [0]
    assert proof.unproved('Your preference for avoiding museums is saved.', ('I avoid places like museums',)) == []


@pytest.mark.parametrize('text', ['你的博物馆偏好已在档。', '你的博物馆偏好已经保存了。', '您的博物馆偏好已保存。',
                                  '你的不吃辣偏好已在档。', '你的精品酒店偏好已经记录。', '你喜欢博物馆的偏好已在档。',
                                  '您对博物馆的偏好已在档。'])
def test_whose_preference_it_is_does_not_count_as_its_topic(text):
    assert proof.unproved(text, ('我喜欢精品酒店', '我喜欢博物馆', '不吃辣')) == []
    assert proof.unproved(text, ('博物馆', '精品酒店', '我不吃辣')) == []
    assert proof.unproved(text, ('我喜欢公园', '我喜欢夜市')) == [0]
    assert proof.unproved(text, None) == [0]
