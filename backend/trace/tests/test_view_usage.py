"""#2687: only explicit token counts from a complete set of model calls."""
import pytest

from cj_trace import view


FIRST = dict(kind='model', key='model.tool_turn.0', prompt_tokens=100, completion_tokens=20, cache_hit_tokens=64)
SECOND = dict(FIRST, key='model.tool_turn.1', completion_tokens=0, cache_hit_tokens=0)


def test_reported_zero_and_missing_cache_are_different():
    assert view._turn_usage([dict(FIRST, cache_hit_tokens=0)], 1) == (100, 20, 0)
    assert view._turn_usage([FIRST, dict(kind='tool'), SECOND], 2) == (200, 20, 64)
    # Even with cache_miss_tokens present, a missing hit count must not be calculated.
    unknown = dict(FIRST, cache_hit_tokens=None, cache_miss_tokens=36)
    assert view._turn_usage([unknown, SECOND], 2) == (200, 20, None)


@pytest.mark.parametrize('hits', [False, -1, 101, '64', 1.5])
def test_bad_cache_count_does_not_hide_reported_input_and_output(hits):
    assert view._turn_usage([dict(FIRST, cache_hit_tokens=hits)], 1) == (100, 20, None)


@pytest.mark.parametrize('calls', [
    None, {}, [], [FIRST], [FIRST, FIRST], [SECOND, FIRST], [FIRST, 'bad'],
    [FIRST, dict(SECOND, prompt_tokens=0, cache_hit_tokens=None)],  # host defaults without a receipt
    [FIRST, dict(SECOND, prompt_tokens=True)], [FIRST, dict(SECOND, completion_tokens=-1)],
])
def test_incomplete_or_ambiguous_calls_never_give_a_partial_sum(calls):
    assert view._turn_usage(calls, 2) == (None, None, None)
