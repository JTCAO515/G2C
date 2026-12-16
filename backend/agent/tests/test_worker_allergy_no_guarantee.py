"""CJ_LIO_ALLERGY_NO_GUARANTEE on the old chain: the streamed answer no longer vouches for a dish."""
import os
from unittest.mock import patch

from cj_message.lio_safety import NO_GUARANTEE, _GUARANTEE_LINE
from test_worker_safety_lines import Planning, run

FIRST = 'Where should we eat something spicy in Chengdu tonight?'
QUESTION = 'What should we order for dinner?'
EARLIER = (FIRST, 'Also my friend is allergic to shellfish, keep that in mind for tonight.')
ANSWER = ('Sit down at a Sichuan place rather than hotpot.\n'
          'Dish names that are safely spicy and shellfish-free by default: 麻婆豆腐, 水煮牛肉, 辣子鸡, 担担面.\n'
          'Show this to the staff: 我对虾蟹贝类过敏。')


def answered(value, planning, lines='0'):
    with patch.dict(os.environ, {NO_GUARANTEE: value}):
        return run(QUESTION, ANSWER, switch=lines, locale='en', planning=planning, chunked=True)


def test_on_the_vouching_sentence_is_replaced_while_streaming():
    status, text = answered('1', Planning(EARLIER))
    assert status == 'completed'
    assert 'shellfish-free' not in text and 'safely spicy' not in text
    assert text.count(_GUARANTEE_LINE['en']) == 1
    assert text.startswith('Sit down at a Sichuan place rather than hotpot.\n')
    assert text.endswith('Show this to the staff: 我对虾蟹贝类过敏。')


def test_it_does_not_wait_for_the_safety_lines_switch_and_works_with_it():
    for lines in ('0', '1'):
        status, text = answered('1', Planning(EARLIER), lines)
        assert status == 'completed' and 'shellfish-free' not in text, lines


def test_off_the_text_is_byte_for_byte_and_nothing_more_is_read():
    planning = Planning(EARLIER)
    assert answered('0', planning) == ('completed', ANSWER)
    assert planning.read == []


def test_on_without_an_allergy_the_text_is_untouched():
    assert answered('1', Planning((FIRST,))) == ('completed', ANSWER)


def test_on_with_an_unreadable_context_and_no_allergy_in_the_message_the_text_is_untouched():
    assert answered('1', Planning(EARLIER, fails=True)) == ('completed', ANSWER)
