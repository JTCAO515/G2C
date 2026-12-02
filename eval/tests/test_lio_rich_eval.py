"""Q-1 (#2011): tappable-answer evaluation and its gates over the place candidate corpus."""
import json

import pytest

import eval.lio_rich_eval as rich


@pytest.fixture(scope='module')
def candidate_pack(tmp_path_factory):
    # Admission removes accepted places from the development pack, but leaves their drafts in candidates.
    candidate_dir = rich.DEV_PACK.parent.parent / 'candidates'
    places = []
    for source in sorted(candidate_dir.glob('*.cand.json')):
        doc = json.loads(source.read_text(encoding='utf-8'))
        places.extend(candidate['draft'] for candidate in doc['candidates'])
    pack = tmp_path_factory.mktemp('lio-rich-eval') / 'places.json'
    pack.write_text(json.dumps({'places': places}, ensure_ascii=False), encoding='utf-8')
    return pack


@pytest.fixture(scope='module')
def place_docs(candidate_pack):
    return rich.dev_docs(candidate_pack)


@pytest.fixture(scope='module')
def report(place_docs):
    return rich.run('dev', docs=place_docs)


def test_the_gates_that_do_not_depend_on_the_unreviewed_aliases(report):
    assert report['entity_precision'] >= rich.TARGETS['entity_precision'], report['entities']['rows']
    assert report['followup_coverage'] == 1.0, report['followups']['uncovered']
    assert report['card_accuracy'] == 1.0, report['cards']['wrong']


def test_recall_on_the_development_pack_is_measured_and_not_below_the_baseline(report):
    # The pack has almost no aliases, so this is a measurement of that gap; the 2026-11-27 baseline is 0.849.
    # Reviewed aliases only raise it: a fall means the linker got worse.
    assert report['entity_recall'] >= rich.TARGETS['entity_recall'], [row for row in report['entities']['rows'] if row['missed']]


def test_the_report_has_every_number_the_acceptance_needs(report):
    for key in ('entity_precision', 'entity_strict_precision', 'entity_recall', 'followup_coverage', 'card_accuracy', 'targets', 'missed'):
        assert key in report
    assert report['entities']['expected'] >= 40 and report['followups']['n'] >= 30 and report['cards']['n'] >= 20


def test_every_annotation_points_at_text_and_a_place_of_the_pack(candidate_pack):
    cases = rich.load_cases()
    ids = {p['id'] for p in json.loads(candidate_pack.read_text(encoding='utf-8'))['places']}
    for case in cases['entities']:
        for surface, pid in case['expected'] + case['acceptable']:
            assert surface in case['answer'] and pid in ids, (case['id'], surface, pid)


def test_a_wrong_link_and_a_missing_one_are_both_counted(place_docs):
    cases = [dict(id='x', adcode='110000', answer='先去故宫博物院。', expected=[['故宫博物院', 'pl_bj_gugong']], acceptable=[]),
             dict(id='y', adcode='110000', answer='先去故宫博物院。', expected=[], acceptable=[]),
             dict(id='z', adcode='110000', answer='今天天气不错。', expected=[['故宫博物院', 'pl_bj_gugong']], acceptable=[])]
    result = rich.entity_metrics(cases, place_docs)
    assert (result['produced'], result['correct'], result['expected'], result['found']) == (2, 1, 2, 1)
    assert result['precision'] == 0.5 and result['recall'] == 0.5


def test_the_command_line_prints_a_report_and_strict_fails_on_a_missed_target(capsys, monkeypatch, place_docs):
    monkeypatch.setattr(rich, 'dev_docs', lambda: place_docs)
    assert rich.main([]) == 0
    assert json.loads(capsys.readouterr().out)['version'] == rich.VERSION
    monkeypatch.setitem(rich.TARGETS, 'entity_recall', 1.01)
    assert rich.main(['--strict']) == 1


def test_an_acceptable_extra_counts_for_precision_but_not_for_strict_precision(place_docs):
    cases = [dict(id='a', adcode='110000', answer='先去故宫博物院。', expected=[], acceptable=[['故宫博物院', 'pl_bj_gugong']]),
             dict(id='b', adcode='110000', answer='先去故宫博物院。', expected=[['故宫博物院', 'pl_bj_gugong']], acceptable=[])]
    result = rich.entity_metrics(cases, place_docs)
    assert (result['produced'], result['correct'], result['acceptable_extra']) == (2, 2, 1)
    assert result['precision'] == 1.0 and result['strict_precision'] == 0.5


def test_a_chip_that_is_a_near_copy_of_the_question_or_of_another_chip_is_not_covered(monkeypatch):
    from cj_message import lio_followups as fu
    monkeypatch.setattr(fu, 'chips_for', lambda question, locale: ['怎么去故宫', '怎么去故宫?', '看地铁'])
    assert rich.followup_metrics([('c1', 'x', 'zh')])['uncovered'] == ['c1']                       # two chips differ only by punctuation
    monkeypatch.setattr(fu, 'chips_for', lambda question, locale: ['How do I get there?', 'Metro map', 'Opening hours'])
    assert rich.followup_metrics([('c2', 'how do i get there', 'en')])['uncovered'] == ['c2']      # the question, case and mark aside
    assert rich.followup_metrics([('c3', 'Is it open?', 'en')])['uncovered'] == []
