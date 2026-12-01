"""Offline cue-detector check for CJ_LIO_MEMORY_EXTRACT_GATE: no preference is ever gated (¥0, no model)."""
from eval.lio_memory_gate_eval import NO_PREFERENCE, PREFERENCE, main, run


def test_the_lists_are_large_enough_and_distinct():
    assert len(PREFERENCE) >= 40 and len(NO_PREFERENCE) >= 25
    assert not set(PREFERENCE) & set(NO_PREFERENCE)


def test_no_preference_is_ever_gated():
    report = run()
    assert report['preference_gated'] == 0, report['preference_misses']
    assert report['preference_total'] == len(PREFERENCE)


def test_the_saved_share_is_reported_as_a_number():
    report = run()
    assert report['no_preference_total'] == len(NO_PREFERENCE)
    assert report['no_preference_gated'] + len(report['no_preference_let_through']) == len(NO_PREFERENCE)
    assert 0 <= report['no_preference_gated_rate'] <= 1


def test_the_entry_point_passes(capsys):
    assert main() == 0
    assert '"preference_gated": 0' in capsys.readouterr().out
