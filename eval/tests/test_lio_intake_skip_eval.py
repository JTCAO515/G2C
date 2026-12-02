"""The intake-skip rule never skips a planning, place-bearing, dated or tool-backed message in the evaluation packs."""
import eval.lio_intake_skip_eval as skip_eval


def test_no_planning_message_is_skipped():
    report = skip_eval.run()
    assert report['planning'] >= 60
    assert report['planning_skipped'] == 0, report['skipped_planning']


def test_the_rule_does_skip_some_generic_consult_questions():
    report = skip_eval.run()
    assert report['consult'] >= 25 and report['consult_skipped'] >= 8, report['skipped_consult']
