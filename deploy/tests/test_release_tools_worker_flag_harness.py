"""Build 100 (#2657, registered by #2814): s-worker-flag.sh writes CJ_LIO_HARNESS (`1` only) and its subject list (trial
subjects only, as a compact JSON array, never `all`) to worker.env only, the list first; read-backs show the list only
as a count; rollback-check counts both. The retired CJ_LIO_TRIP_AUTOSAVE names still refuse every write, these two
included (#2913 review P3). Nothing here reaches Hong Kong: ssh is never started."""
import json
import os
from unittest.mock import patch

import pytest

from deploy.hk import configuration
from deploy.tests.test_release_tools_worker_flag_dialogue import host
from deploy.tests.test_release_tools_worker_flag_safety import run
from deploy.tests.worker_flag_fake_host import FakeHost
from cj_api.lio_harness import switch

SWITCH, LIST = switch.SWITCH, switch.SUBJECTS
OTHERS = (switch.EFFORT, switch.DECLINE, switch.PII_MASK)   # registered by the image, not writable by the script yet
A, B = 'm4-synthetic-demo-aaaaaaaaaaaa', 'm4-synthetic-demo-bbbbbbbbbbbb'
COHORT = 'm4-synthetic-cohort-01'   # invited, not a trial account: the dialogue list takes it, this one does not
RETIRED = ('CJ_LIO_TRIP_AUTOSAVE', 'CJ_LIO_TRIP_AUTOSAVE_SUBJECTS_JSON')


def value(c, arg):
    return c['roster_value'](arg, c['TRIAL'], False)


def fake_host(tmp_path, worker='', invited=(A, B, COHORT), **more):
    secrets = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES['worker']['worker']))
    return FakeHost(tmp_path, worker=secrets + worker,
                    common='CJ_BETA_SUBJECTS_JSON=' + json.dumps(list(invited), separators=(',', ':')) + '\n', **more)


def test_names_are_the_readers_and_registered_for_the_worker_only():
    c = host()
    assert (c['HARNESS'], c['HLIST'], c['EVERYONE']) == (SWITCH, LIST, switch.EVERYONE)
    for name in (SWITCH, LIST):
        assert name in configuration.LIO_SWITCHES and name not in configuration.COMMON_ENV_NAMES
        assert name in c['KEYS'] and name in c['NEWER'] and name in c['WORKER_ONLY'] and name not in c['LABOFF']
    assert c['ON'][SWITCH] == '1' and LIST not in c['ON'] and set(c['LISTS']) == {LIST, c['ROSTER']}
    # the chain's other three names stay out of the script until their own conditions are met
    for name in OTHERS:
        assert name in configuration.LIO_SWITCHES
        assert name not in c['KEYS'] and name not in c['SHOWN'] and name not in c['ON']
    # the retired names are still only refused
    assert tuple(c['RETIRED']) == RETIRED and not set(RETIRED) & (set(c['KEYS']) | set(c['SHOWN']) | set(c['ON']))


def test_an_invited_subject_of_the_trial_form_is_a_trial_account():
    """What the list check relies on (#2953 review P3-2): the loader starts only when the trial (demo) list is exactly
    the invited subjects that begin with the trial prefix, and each of them has the TRIAL form. So a subject the script
    accepts (TRIAL form, invited) is in the trial list of any worker that is running."""
    c = host()
    import re

    def loaded(invited, demo):
        environ = {'CJ_BETA_SUBJECTS_JSON': json.dumps(invited), configuration.DEMO_SUBJECTS: json.dumps(demo),
                   'CJ_BETA_DB_TARGET': 'hk-local'}
        with patch.dict(os.environ, environ, clear=True):
            return configuration.beta_subjects()

    subjects, demo = loaded([A, B, COHORT], [A, B])
    assert demo == frozenset((A, B)) and all(re.fullmatch(c['TRIAL'], s) for s in demo)
    assert re.fullmatch(c['TRIAL'], COHORT) is None and COHORT not in demo
    # an invited subject of the trial form that the trial list leaves out: the worker does not start
    with pytest.raises(ValueError):
        loaded([A, B, COHORT], [A])
    # a trial-list subject that is not invited, or not of the TRIAL form: the worker does not start either
    with pytest.raises(ValueError):
        loaded([A, COHORT], [A, B])
    for odd in (A + 'a', A[:-1], A.upper(), 'm4-synthetic-demo-' + 'a' * 11 + '-'):
        assert re.fullmatch(c['TRIAL'], odd) is None
        with pytest.raises(ValueError):
            loaded([odd, COHORT], [odd])


def test_list_value_is_the_readers_format_and_never_all():
    c = host()
    assert value(c, A) == '["%s"]' % A and value(c, A + ',' + B) == json.dumps([A, B], separators=(',', ':'))
    many = ','.join('m4-synthetic-demo-%012d' % i for i in range(256))
    assert len(json.loads(value(c, many))) == 256
    for bad in ('', 'all', 'ALL', A + ',' + A, A + ',', COHORT, A + ',' + COHORT, 'm4-synthetic-demo-', A.upper(), A + 'a', A[:-1],
                'G2C@01', many + ',m4-synthetic-demo-zzzzzzzzzzzz'):
        with pytest.raises(AssertionError):
            value(c, bad)
    # the dialogue list keeps its own rules: `all` and any invited synthetic subject
    assert c['roster_value']('all') == 'all' and c['roster_value'](COHORT) == '["%s"]' % COHORT
    # what the script writes is what the reader turns on for exactly those subjects
    from cj_api.local_app import ISSUER, scope_for
    a, b = scope_for(ISSUER, A), scope_for(ISSUER, B)
    environ = {SWITCH: c['ON'][SWITCH], LIST: value(c, A)}
    assert switch.harness_enabled(a, environ=environ) is True and switch.harness_enabled(b, environ=environ) is False
    # either line alone is off, which is why the order of the two writes carries no risk
    assert switch.harness_enabled(a, environ={LIST: value(c, A)}) is False
    assert switch.harness_enabled(a, environ={SWITCH: '1'}) is False


def test_read_backs_never_show_a_subject():
    c = host()
    shown = c['shown']
    assert shown(LIST, None) is None and shown(LIST, json.dumps([A, B])) == 'n=2'
    assert shown(LIST, 'all') == 'all'   # never written by the script; a hand-written one is reported as it is read
    for unreadable in ('not json', '{"a":1}', '[]', json.dumps([A, A]), json.dumps([A, '']), json.dumps([A, 1]), json.dumps([[A]])):
        assert shown(LIST, unreadable) == 'unexpected', unreadable
    assert shown(SWITCH, '1') == '1' and shown(SWITCH, A) == 'unexpected'


def test_script_arguments(tmp_path):
    for args in (('set', SWITCH + '=1'), ('set', LIST + '=' + A), ('set', LIST + '=' + A + ',' + B),
                 ('unset', SWITCH, 'unchecked'), ('unset', LIST, 'a' * 64)):
        code, reached = run(*args, tmp_path=tmp_path)
        assert code == 0 and reached is not None and ' '.join(args) in reached, args
    many = ','.join('m4-synthetic-demo-%012d' % i for i in range(256))
    code, reached = run('set', LIST + '=' + many, tmp_path=tmp_path)
    assert code == 0 and reached is not None
    for bad in (SWITCH + '=on', SWITCH + '=0', SWITCH + '=2', SWITCH + '=', SWITCH + '=1 ', LIST + '=', LIST + '=all', LIST + '=ALL',
                LIST + '=["%s"]' % A, LIST + '=' + A + ' ' + B, LIST + '=' + A + ',', LIST + '=' + COHORT, LIST + '=' + A + ',' + COHORT,
                LIST + '=' + A + 'a', LIST + '=' + many + ',m4-synthetic-demo-zzzzzzzzzzzz', LIST + '=' + A + ';id'):
        code, reached = run('set', bad, tmp_path=tmp_path)
        assert code == 1 and reached is None, bad
    for name in OTHERS:
        for args in (('set', name + '=1'), ('set', name + '=on'), ('unset', name, 'unchecked')):
            code, reached = run(*args, tmp_path=tmp_path)
            assert code == 1 and reached is None, args


def test_the_two_new_keys_can_be_written_the_list_first(tmp_path):
    c = host()
    fake = fake_host(tmp_path)
    before = fake.read('worker.env')
    # the switch without its list is refused (it would be off for everybody)
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code != 0 and LIST + ' must be in worker.env first' in err and fake.read('worker.env') == before
    # a trial-form subject that is not invited is refused, and its name is not printed
    stranger = 'm4-synthetic-demo-cccccccccccc'
    code, report, err = fake.run('set', LIST + '=' + A + ',' + stranger, constants=c)
    assert code != 0 and 'not in CJ_BETA_SUBJECTS_JSON' in err and stranger not in err and fake.read('worker.env') == before
    # the host program refuses `all` and a non-trial subject by itself too (the wrapper is not the only check)
    for bad in ('all', COHORT, A + ',' + COHORT):
        code, report, err = fake.run('set', LIST + '=' + bad, constants=c)
        assert code != 0 and 'bad argument' in err and fake.read('worker.env') == before, bad
    assert fake.recreates() == 0
    # the list, as a compact JSON array, read back only as a count; then the switch
    code, report, err = fake.run('set', LIST + '=' + A + ',' + B, constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][LIST] == 'n=2', (err, report)
    assert A not in json.dumps(report) and B not in json.dumps(report)
    listed = before + (LIST + '=' + json.dumps([A, B], separators=(',', ':')) + '\n').encode()
    assert fake.read('worker.env') == listed
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][SWITCH] == '1' and fake.recreates() == 2
    assert fake.read('worker.env') == listed + (SWITCH + '=1\n').encode()
    # what is now in worker.env loads, and turns the chain on for exactly the listed subjects
    from cj_api.local_app import ISSUER, scope_for
    with patch.dict(os.environ, {}, clear=True):
        configuration.load_secret_environment('worker', root=fake.root)
        assert switch.harness_enabled(scope_for(ISSUER, A)) is True and switch.harness_enabled(scope_for(ISSUER, COHORT)) is False
    # a second identical set changes nothing; another list is refused until the first is unset
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code == 0 and report['changed'] is False and fake.recreates() == 2
    code, report, err = fake.run('set', LIST + '=' + A, constants=c)
    assert code != 0 and 'unset it first' in err and fake.recreates() == 2
    code, report, err = fake.run('show', constants=c)
    assert code == 0 and report['present'][SWITCH] == 1 and report['present'][LIST] == 1 and report['registered']['harness'] is True
    assert report['seen'][LIST] == 'n=2' and A not in json.dumps(report) and report['rollback_ready'] is False
    # rollback-check counts both until both are unset; unsetting the list is never restricted, even with the switch on
    code, report, err = fake.run('rollback-check', constants=c)
    assert code != 0 and report['present']['worker.env'][SWITCH] == 1 and report['present']['worker.env'][LIST] == 1
    assert '16c61426' in err
    code, report, err = fake.run('unset', LIST, 'unchecked', constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][LIST] is None and report['seen'][SWITCH] == '1'
    code, report, err = fake.run('rollback-check', constants=c)
    assert code != 0 and report['present']['worker.env'][SWITCH] == 1
    code, report, err = fake.run('unset', SWITCH, 'unchecked', constants=c)
    assert code == 0 and report['ok'] is True
    assert fake.read('worker.env') == before
    code, report, err = fake.run('rollback-check', constants=c)
    assert code == 0 and report['rollback_ready'] is True


@pytest.mark.parametrize('held', ['all', '[]', 'not json', '{"a":1}', '["%s"]' % COHORT, '["%s","%s"]' % (A, COHORT),
                                  '["%s", "%s"]' % (A, B), '["%s","%s"]' % (A, A), '[1]', '[["%s"]]' % A, ' ["%s"]' % A])
def test_the_switch_is_refused_over_a_list_this_script_did_not_write(tmp_path, held):
    """#2953 review P3-1: a hand-written `all` (or any value but the script's own compact list of trial subjects) in
    worker.env must not be turned on by `set CJ_LIO_HARNESS=1`."""
    c = host()
    fake = fake_host(tmp_path)
    fake.write('worker.env', fake.read('worker.env') + (LIST + '=' + held + '\n').encode('utf-8', 'surrogateescape'))
    before = fake.read('worker.env')
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code != 0 and 'is not a list of trial subjects as this script writes it' in err and 'nothing written' in err
    assert fake.read('worker.env') == before and fake.recreates() == 0
    assert A not in err and COHORT not in err   # the value is compared, never printed
    # it can always be taken off, and the script's own list then turns on as usual
    code, report, err = fake.run('unset', LIST, 'unchecked', constants=c)
    assert code == 0 and report['ok'] is True, err
    code, report, err = fake.run('set', LIST + '=' + A + ',' + B, constants=c)
    assert code == 0 and report['ok'] is True, err
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][SWITCH] == '1', err


def test_the_switch_is_refused_over_a_list_line_that_is_not_text(tmp_path):
    c = host()
    fake = fake_host(tmp_path)
    fake.write('worker.env', fake.read('worker.env') + LIST.encode() + b'=["m4-synthetic-demo-\xff"]\n')
    before = fake.read('worker.env')
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code != 0 and 'is not a list of trial subjects as this script writes it' in err
    assert fake.read('worker.env') == before and fake.recreates() == 0


def test_a_hand_written_all_is_shown_as_it_is_read(tmp_path):
    c = host()
    fake = fake_host(tmp_path, worker=LIST + '=all\n')
    code, report, err = fake.run('show', constants=c)
    assert code == 0 and report['seen'][LIST] == 'all' and report['present'][LIST] == 1


def test_unset_with_the_sha_of_the_set_gives_back_the_same_file(tmp_path):
    c = host()
    fake = fake_host(tmp_path)
    before = fake.read('worker.env')
    code, first, err = fake.run('set', LIST + '=' + A, constants=c)
    code, second, err = fake.run('set', SWITCH + '=1', constants=c)
    assert second['ok'] is True and second['before'] == first['after']
    code, report, err = fake.run('unset', SWITCH, '0' * 64, constants=c)
    assert code != 0 and 'does not give the expected file' in err
    code, report, err = fake.run('unset', SWITCH, second['before'], constants=c)
    assert code == 0 and report['ok'] is True
    code, report, err = fake.run('unset', LIST, first['before'], constants=c)
    assert code == 0 and report['ok'] is True and fake.read('worker.env') == before


@pytest.mark.parametrize('where', ['api.env', 'common.env'])
@pytest.mark.parametrize('name', [SWITCH, LIST])
def test_set_refuses_while_another_file_holds_the_name(tmp_path, where, name):
    c = host()
    fake = fake_host(tmp_path, worker='' if name == LIST else LIST + '=["%s"]\n' % A)
    fake.write(where, fake.read(where).decode() + name + '=1\n')
    before = fake.read('worker.env')
    code, report, err = fake.run('set', name + ('=1' if name == SWITCH else '=' + A), constants=c)
    assert code != 0 and where in err and fake.read('worker.env') == before and fake.recreates() == 0


def test_an_image_that_does_not_register_the_names_is_refused(tmp_path):
    """An image built before #2814 does not know the names: its worker would not start with either line."""
    c = host()
    older = [name for name in c['SHOWN'] if name not in (SWITCH, LIST)]
    fake = fake_host(tmp_path, known=older)
    before = fake.read('worker.env')
    code, report, err = fake.run('set', LIST + '=' + A, constants=c)
    assert code != 0 and 'does not register this key' in err and fake.read('worker.env') == before and fake.recreates() == 0
    code, report, err = fake.run('show', constants=c)
    assert code == 0 and report['registered']['harness'] is False and report['registered']['dialogue'] is True
    # one of the two is not enough for `show` to call the pair registered
    half = fake_host(tmp_path / 'half', known=older + [LIST])
    code, report, err = half.run('show', constants=c)
    assert code == 0 and report['registered']['harness'] is False


@pytest.mark.parametrize('line', [RETIRED[0] + '=on', RETIRED[0] + '=off', RETIRED[1] + '=["a"]'])
@pytest.mark.parametrize('step', ['list', 'switch', 'unset-list', 'unset-switch'])
def test_a_retired_line_in_worker_env_still_refuses_every_write_of_the_new_keys(tmp_path, line, step):
    """#2913 review P3: the refusal is kept. The image no longer registers the retired names, so the recreate that
    follows any write would not start the worker."""
    c = host()
    held = {'list': '', 'switch': LIST + '=["%s"]\n' % A, 'unset-list': LIST + '=["%s"]\n' % A,
            'unset-switch': LIST + '=["%s"]\n' % A + SWITCH + '=1\n'}[step]
    args = {'list': ('set', LIST + '=' + A), 'switch': ('set', SWITCH + '=1'), 'unset-list': ('unset', LIST, 'unchecked'),
            'unset-switch': ('unset', SWITCH, 'unchecked')}[step]
    fake = fake_host(tmp_path, worker=held + line + '\n')
    before = fake.read('worker.env')
    code, report, err = fake.run(*args, constants=c)
    assert code != 0 and 'is retired' in err and 'nothing written' in err
    assert fake.read('worker.env') == before and fake.recreates() == 0
    # the same write goes through once the retired line is gone
    clean = fake_host(tmp_path / 'clean', worker=held)
    code, report, err = clean.run(*args, constants=c)
    assert code == 0 and report['ok'] is True and clean.recreates() == 1, err


@pytest.mark.parametrize('args', [('set', RETIRED[0] + '=on'), ('set', RETIRED[0] + '=1'), ('set', RETIRED[1] + '=' + A),
                                  ('set', RETIRED[1] + '=all'), ('unset', RETIRED[0], 'unchecked'), ('unset', RETIRED[1], 'a' * 64)])
def test_the_retired_names_themselves_are_still_refused_before_ssh(args, tmp_path):
    code, reached = run(*args, tmp_path=tmp_path)
    assert code == 1 and reached is None, args
