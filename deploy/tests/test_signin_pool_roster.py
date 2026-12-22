"""Pool subjects into the Hong Kong rosters (runbook signin-hk-runbook-open v4.3 step 1b): s-signin-pool-roster.py.

The host program's pure part (everything above MAIN) runs here on synthetic files shaped like Hong Kong's; the result
must pass the same parsers the API and the worker start with, change no other line, and come back byte for byte
through the saved lines `restore` writes."""
import ast
import base64
import gzip
import json
from pathlib import Path
import runpy

import pytest

from cj_usage.authorization_budget import DEMO_DEADLINE
from cj_memory.typed_local import TypedConfiguration
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_api import lio_memory_gate
from deploy.hk import configuration

ROOT = Path(__file__).resolve().parents[2]
TOOL = runpy.run_path(str(ROOT / 'deploy/release-tools/s-signin-pool-roster.py'), run_name='not_main')
HOST = {}
exec(compile(TOOL['HOST'], 's-signin-pool-roster-host', 'exec'), HOST)  # __name__ is not __main__: pure part only

DEMO = ['m4-synthetic-demo-%012d' % i for i in range(3)]
PAIR = ['m4-synthetic-660-0123456789ab-zh', 'm4-synthetic-660-0123456789ab-en']
PROFILE = dict(subjects=['self'], slots={'quiet.entrance': dict(kind='preference', collection_allowed=True,
                                                                semantic_resolved=True)},
               extents=['long_term'], context_ids=[])
SELECTION = dict(subject='self', slots=['quiet.entrance'], max_bytes=1000)


def b64(raw):
    return base64.b64encode(raw).decode()


def files(*, gz=True, spaced=False, demo=DEMO, profile_of=lambda s: PROFILE, gate='full', pool=None, plugins=None):
    """pool: the CJ_SIGNIN_POOL_SUBJECTS_JSON list (None: no line); plugins: {roster name: list} for api/worker."""
    plugins = plugins or {}
    everyone = PAIR + demo
    collection = dict(version='local-memory-typed.1', collection=dict(
        version='local-memory-policy.1', expires_at=DEMO_DEADLINE.isoformat(),
        profiles={s: profile_of(s) for s in everyone}), travel_contexts={s: [] for s in everyone})
    run = dict(version='local-memory-run.2', collection=collection, selections={s: SELECTION for s in everyone})
    enc = (lambda v: b64(gzip.compress(json.dumps(v).encode(), mtime=0))) if gz else (lambda v: b64(json.dumps(v).encode()))
    suffix = '_GZIP_B64' if gz else '_B64'
    dump = (lambda v: json.dumps(v)) if spaced else (lambda v: json.dumps(v, separators=(',', ':')))
    common = '\n'.join(['CJ_ENV=local', 'CJ_BETA_SUBJECTS_JSON=' + dump(everyone), 'CJ_BETA_DEMO_SUBJECTS_JSON=' + dump(demo),
                        'CJ_BETA_ASSEMBLY_SUBJECTS_JSON=' + dump(PAIR), 'CJ_LIO_MEMORY_EXTRACT_GATE=1']
                       + ([] if gate is None else ['CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=' + dump(gate)] if type(gate) is list
                          else ['CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=' + gate[4:]] if gate.startswith('raw:')
                          else ['CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=' + dump(demo)])
                       + ([] if pool is None else ['CJ_SIGNIN_POOL_SUBJECTS_JSON=' + dump(pool)])
                       + ['CJ_BETA_DB_TARGET=hk-local', '']).encode()
    roster = lambda role: [k + '=' + dump(v) for k, v in plugins.items() if k in HOST['PLUGINS'][role]]
    api = '\n'.join(['CJ_SUPABASE_RUNTIME_URI=postgresql://x', 'CJ_BETA_TYPED_MEMORY_POLICY' + suffix + '=' + enc(collection),
                     'CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON=' + dump(everyone)] + roster('api')
                    + ['CJ_FORMAL_SIGNIN_METHODS=email', '']).encode()
    worker = '\n'.join(['CJ_SUPABASE_RUNTIME_URI=postgresql://y', 'CJ_BETA_MEMORY_RUN_POLICY' + suffix + '=' + enc(run)]
                       + roster('worker') + ['CJ_BETA_ASSEMBLY_RUN_CREDENTIAL_SUBJECTS_JSON=' + dump(PAIR), '']).encode()
    return dict(common=common, api=api, worker=worker)


def env_of(raw):
    return dict(line.split('=', 1) for line in raw.decode().splitlines() if line)


NEW = ['m4-synthetic-demo-newsubject01', 'm4-synthetic-demo-newsubject02']


@pytest.mark.parametrize('gz', (True, False))
@pytest.mark.parametrize('spaced', (True, False))
def test_add_puts_the_subjects_in_every_roster_the_loaders_read(gz, spaced, monkeypatch):
    before = files(gz=gz, spaced=spaced)
    after = HOST['add'](before, NEW)
    common, api, worker = env_of(after['common']), env_of(after['api']), env_of(after['worker'])
    for name, value in {**common, **api, **worker}.items():
        monkeypatch.setenv(name, value)
    # common.env: both lists, and the demo list is exactly the demo part of the invited list (configuration.py).
    subjects, demo = configuration.beta_subjects()
    assert demo == frozenset(DEMO + NEW) and set(NEW) <= set(subjects)
    # api.env: the typed policy parses and carries a profile and travel contexts for each new subject.
    typed = TypedConfiguration.from_bytes(configuration.typed_policy_bytes())
    assert set(NEW) <= set(typed.collection.profiles) and all(typed.travel_contexts[s] == frozenset() for s in NEW)
    assert set(DEMO + NEW) <= set(json.loads(api['CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON']))
    # worker.env: the run policy parses; its selections equal its profiles and cover the planning subjects.
    run = TypedRuntimeConfiguration.from_bytes(configuration.memory_run_policy_bytes())
    assert frozenset(run.selections) == frozenset(run.collection.collection.profiles) >= frozenset(DEMO + NEW)
    # common.env: the full memory-gate list (P3-8) now names the new subjects too, as the gate module reads it.
    from cj_api.local_app import ISSUER, scope_for
    assert json.loads(common[lio_memory_gate.SUBJECTS]) == DEMO + NEW
    assert all(lio_memory_gate.gate_for(scope_for(ISSUER, s)) for s in DEMO + NEW)
    # Not touched: the assembly pair and its worker lists, everything else.
    assert common['CJ_BETA_ASSEMBLY_SUBJECTS_JSON'] == env_of(before['common'])['CJ_BETA_ASSEMBLY_SUBJECTS_JSON']
    assert worker['CJ_BETA_ASSEMBLY_RUN_CREDENTIAL_SUBJECTS_JSON'] == env_of(before['worker'])['CJ_BETA_ASSEMBLY_RUN_CREDENTIAL_SUBJECTS_JSON']
    # common.env: the formal pool roster (#2565) is new, a last line holding exactly the new subjects.
    assert json.loads(common['CJ_SIGNIN_POOL_SUBJECTS_JSON']) == NEW
    assert after['common'].split(b'\n')[-2].startswith(b'CJ_SIGNIN_POOL_SUBJECTS_JSON=')
    for f in before:
        b, a = before[f].split(b'\n'), after[f].split(b'\n')
        assert len(a) == len(b) + (f == 'common')
        other = lambda ls: [x for x in ls if x.split(b'=', 1)[0].decode() not in HOST['ADD_KEYS'][f]]
        assert other(a) == other(b)
    # Same encoding and separators as before.
    assert ('CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64' in api) is gz and ('CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64' in worker) is gz
    assert (', ' in common['CJ_BETA_DEMO_SUBJECTS_JSON']) is spaced


def test_gzip_is_one_member_with_a_fixed_time():
    after = HOST['add'](files(), NEW)
    raw = base64.b64decode(env_of(after['api'])['CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64'])
    assert raw[:4] == b'\x1f\x8b\x08\x00' and raw[4:8] == b'\0\0\0\0'  # no file name, mtime 0
    assert HOST['add'](files(), NEW) == after  # deterministic


def test_restore_lines_give_back_the_files_byte_for_byte():
    before = files(spaced=True)
    after = HOST['add'](before, NEW)
    saved = HOST['changed_lines'](before, after)
    assert set(saved) == {'common', 'api', 'worker'}
    assert set(saved['common']) == {'CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON', lio_memory_gate.SUBJECTS,
                                    'CJ_SIGNIN_POOL_SUBJECTS_JSON'}
    assert set(saved['api']) == {'CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64', 'CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON'}
    assert set(saved['worker']) == {'CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64'}
    assert saved['common']['CJ_SIGNIN_POOL_SUBJECTS_JSON'] is None  # the line was new: restore takes it away
    assert HOST['restored'](after, json.loads(json.dumps(saved))) == before  # saved.json round trip


def test_readd_after_restore_writes_what_the_add_wrote_and_restores_again():
    before = files(spaced=True)
    after = HOST['add'](before, NEW)
    back = HOST['restored'](after, HOST['changed_lines'](before, after))
    assert back == before
    saved = json.loads(json.dumps(dict(subjects=NEW)))  # saved.json of that add
    again = HOST['add'](back, HOST['readd_subjects'](saved))
    assert again == after
    assert HOST['restored'](again, HOST['changed_lines'](back, again)) == before
    with pytest.raises(AssertionError, match='bad new subjects'):  # not taken out yet: refused, nothing doubled
        HOST['add'](after, HOST['readd_subjects'](saved))


@pytest.mark.parametrize('saved', ({}, [], dict(subjects=[]), dict(subjects='m4-synthetic-demo-newsubject01'),
                                   dict(subjects=[NEW[0], NEW[0]]), dict(subjects=['m4-synthetic-660-0123456789ab-zh']),
                                   dict(subjects=['m4-synthetic-demo-%012d' % i for i in range(51)])))
def test_readd_takes_only_a_valid_subject_list(saved):
    with pytest.raises(AssertionError, match='no valid subject list'):
        HOST['readd_subjects'](saved)


def test_readd_mode_uses_a_new_add_probe_that_restore_takes_back():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    assert "mode=='readd' and re.fullmatch(r'roster-add-" in main
    assert "again=readd_subjects(json.loads((A/'saved.json').read_text()))" in main
    assert "if mode in('add','readd','plugins'):" in main
    assert "B=R/'probes'/('roster-'+('plugins' if mode=='plugins' else 'add')+'-'+stamp" in main
    assert "subjects=fresh(existing,int(arg)) if mode=='add' else again" in main


def test_add_refuses_a_subject_left_in_a_memory_roster():
    f = files()
    stray = NEW[0]
    f['api'] = f['api'].replace(json.dumps(PAIR + DEMO, separators=(',', ':')).encode(),
                                json.dumps(PAIR + DEMO + [stray], separators=(',', ':')).encode())
    with pytest.raises(AssertionError, match='already in a memory roster'):
        HOST['add'](f, [stray])


def test_add_only_adds():
    with pytest.raises(AssertionError, match='bad new subjects'):
        HOST['add'](files(), [DEMO[0]])
    with pytest.raises(AssertionError, match='bad new subjects'):
        HOST['add'](files(), ['m4-synthetic-demo-UPPER0000000'])
    with pytest.raises(AssertionError, match='bad new subjects'):
        HOST['add'](files(), [NEW[0], NEW[0]])


def test_add_refuses_past_the_demo_bound():
    demo = ['m4-synthetic-demo-%012d' % i for i in range(255)]
    with pytest.raises(AssertionError, match='exceed 256'):
        HOST['add'](files(demo=demo), NEW)
    assert HOST['add'](files(demo=demo), NEW[:1])


def test_add_refuses_when_demo_subjects_do_not_share_one_profile():
    other = dict(PROFILE, extents=['long_term', 'trip'])
    with pytest.raises(AssertionError, match='no memory template shared exactly by 95%'):
        HOST['add'](files(profile_of=lambda s: other if s == DEMO[1] else PROFILE), NEW)


NARROW = dict(PROFILE, slots={'travel.pace': dict(kind='preference', collection_allowed=True, semantic_resolved=True)})


@pytest.mark.parametrize('size, refused', ((19, True), (20, False), (206, False)))
def test_add_copies_the_template_at_least_95_percent_share(size, refused):
    """Coordinator 12-08 (#2565): one narrowed subject (like demo index 205) no longer blocks `add`; new subjects get
    the majority template, the narrowed one stays as it is, and the report names only its index and field names."""
    demo = ['m4-synthetic-demo-%012d' % i for i in range(size)]
    before = files(demo=demo, profile_of=lambda s: NARROW if s == demo[-1] else PROFILE)
    if refused:
        with pytest.raises(AssertionError, match='no memory template shared exactly by 95%'):
            HOST['add'](before, NEW)
        return
    template, report = HOST['templates'](before)
    assert template['profile'] == PROFILE and report['shared'] == size - 1 and report['demo'] == size
    assert report['outliers'] == [[size - 1, ['profile.slots', 'run_profile.slots']]]
    assert 'travel.pace' not in json.dumps(report) and 'quiet.entrance' not in json.dumps(report)  # names of fields only
    assert report['sha256'] == HOST['digest'](HOST['canon'](template).encode())
    after = HOST['add'](before, NEW)
    typed = TypedConfiguration.from_bytes(gzip.decompress(base64.b64decode(env_of(after['api'])[
        'CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64'])))
    assert all(typed.collection.profiles[s] == typed.collection.profiles[demo[0]] for s in NEW)
    assert typed.collection.profiles[demo[-1]] != typed.collection.profiles[demo[0]]
    # The same template keeps the same sha256 (the runbook pins it before step 1b).
    assert HOST['templates'](files(demo=demo[:-1]))[1]['sha256'] == report['sha256']


def test_differing_names_fields_only_and_stops_at_two_levels():
    a = dict(profile=dict(slots={'x': 1}, extents=['a']), selection=dict(max_bytes=1))
    b = dict(profile=dict(slots={'x': 2}, extents=['a']), selection=dict(max_bytes=1, extra=True))
    assert HOST['differing'](a, b) == ['profile.slots', 'selection.extra']
    assert HOST['differing'](a, a) == []


def test_add_refuses_a_roster_without_every_demo_subject():
    f = files()
    f['api'] = f['api'].replace(json.dumps(PAIR + DEMO, separators=(',', ':')).encode(),
                                json.dumps(PAIR + DEMO[:2], separators=(',', ':')).encode())
    with pytest.raises(AssertionError, match='must list every demo subject'):
        HOST['add'](f, NEW)


def test_add_refuses_both_policy_encodings_or_a_doubled_key():
    f = files()
    f['api'] += b'CJ_BETA_TYPED_MEMORY_POLICY_B64=e30=\n'
    with pytest.raises(AssertionError, match='exactly one of'):
        HOST['add'](f, NEW)
    f = files()
    f['common'] += b'CJ_BETA_DEMO_SUBJECTS_JSON=[]\n'
    with pytest.raises(AssertionError, match='more than once'):
        HOST['add'](f, NEW)


def test_fresh_subjects_match_the_pool_pattern_and_avoid_existing_ones():
    draws = iter('0' * 12 + 'a' * 12 + 'b' * 12)
    out = HOST['fresh']({'m4-synthetic-demo-000000000000'}, 2, choice=lambda alphabet: next(draws))
    assert out == ['m4-synthetic-demo-aaaaaaaaaaaa', 'm4-synthetic-demo-bbbbbbbbbbbb']
    assert all(HOST['DEMO_RE'].fullmatch(s) for s in HOST['fresh'](set(), 50))
    with pytest.raises(AssertionError):
        HOST['fresh'](set(), 51)


def test_host_program_stays_python36_and_stdlib_only():
    tree = ast.parse(TOOL['HOST'], feature_version=(3, 6))
    modules = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    modules |= {node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert modules <= {'base64', 'fcntl', 'gzip', 'hashlib', 'io', 'json', 'os', 're', 'secrets', 'signal', 'stat',
                       'subprocess', 'sys', 'time', 'zlib', 'datetime', 'pathlib'}
    source = TOOL['HOST']
    assert 'fromisoformat' not in source and 'capture_output' not in source and 'text=True' not in source
    assert 'gzip.compress' not in source  # its mtime argument is 3.8+; GzipFile(mtime=0) is 3.6
    assert "if not __debug__:raise SystemExit" in source


def test_host_program_never_prints_a_file_line_or_policy():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    prints = [line for line in main.splitlines() if 'print(' in line]
    assert prints and all('json.dumps(out' in line or 'json.dumps(report' in line or "print(json.dumps(out))" in line
                          for line in prints)
    # The report carries sha256, sizes, subjects (no secret: the database holds them), pre-check words; saved.json
    # (old roster and policy lines, no credential) stays 0600 in the 0700 probe directory.
    assert "os.chmod(str(B/'saved.json'),0o600)" in main and 'B.mkdir(mode=0o700)' in main


def test_writes_only_with_services_stopped_under_the_shared_lock_after_the_loader_check():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    assert "probes/common-flag.lock" in main and "'backup running'" in main
    assert main.index("assert not running(API_C) and not running(WORKER_C)") < main.index('pre=precheck(cand,image,') \
        < main.index("if f in changed:replace(f,new[f],files[f])")
    assert "'--network=none','--read-only'" in main and "'--env-file',str(cand['common'])" in main
    assert "Runtime.load('/tmp/roster-check',worker=role=='worker')" in main


@pytest.mark.parametrize('argv', ([], ['add'], ['add', '0'], ['add', '51'], ['add', 'x'], ['show', 'x'],
                                  ['restore'], ['restore', '../x'], ['restore', 'roster-add-20261208T190000Z'],
                                  ['readd'], ['readd', '../x'], ['readd', '2'], ['remove', '1'], ['plugins', '1'],
                                  ['readd', 'roster-plugins-20261208T193000Z-4242']))
def test_wrapper_refuses_anything_but_its_modes(argv, monkeypatch):
    monkeypatch.setitem(TOOL['main'].__globals__, 'subprocess', None)
    assert TOOL['main'](argv) == 2


def test_wrapper_sends_the_program_on_stdin(monkeypatch):
    seen = {}

    class Done:
        returncode = 0

    class Fake:
        @staticmethod
        def run(argv, input, timeout):
            seen.update(argv=argv, input=input)
            return Done()
    monkeypatch.setitem(TOOL['main'].__globals__, 'subprocess', Fake)
    assert TOOL['main'](['restore', 'roster-add-20261208T193000Z-4242']) == 0
    assert seen['argv'][-5:] == ['python3', '-E', '-', 'restore', 'roster-add-20261208T193000Z-4242']
    assert seen['input'] == TOOL['HOST'].encode()
    assert TOOL['main'](['readd', 'roster-add-20261208T193000Z-4242']) == 0
    assert seen['argv'][-2:] == ['readd', 'roster-add-20261208T193000Z-4242']
    assert TOOL['main'](['plugins']) == 0 and seen['argv'][-1:] == ['plugins']
    assert TOOL['main'](['restore', 'roster-plugins-20261208T193000Z-4242']) == 0


def test_rosters_follow_the_configuration_names():
    from deploy.hk import plugin_roster
    keys = HOST['ADD_KEYS']
    assert keys['common'] == ('CJ_BETA_SUBJECTS_JSON', configuration.DEMO_SUBJECTS, lio_memory_gate.SUBJECTS,
                              configuration.SIGNIN_POOL_SUBJECTS)
    assert lio_memory_gate.SUBJECTS in configuration.COMMON_ENV_NAMES  # common.env carries it in Hong Kong
    assert configuration.SIGNIN_POOL_SUBJECTS in configuration.COMMON_ENV_NAMES
    assert set(keys['api']) == {configuration.TYPED_POLICY, configuration.TYPED_POLICY_GZIP, configuration.TYPED_MESSAGE_SUBJECTS}
    assert set(keys['worker']) == {configuration.MEMORY_RUN_POLICY, configuration.MEMORY_RUN_POLICY_GZIP}
    # #2565: `plugins` writes exactly the rosters the plug-ins read, in the file of the role that reads them.
    assert HOST['PLUGINS'] == dict(common=(), **plugin_roster.PLUGIN_ROSTERS)
    assert HOST['KEYS'] == {f: keys[f] + HOST['PLUGINS'][f] for f in keys}
    assert HOST['MAX_DEMO'] == configuration.MAX_DEMO_SUBJECTS
    assert not any('ASSEMBLY' in k for ks in keys.values() for k in ks)


def test_reports_say_to_start_with_a_recreate_of_both_compose_files():
    # common.env reaches the containers through env_file, read only at creation (C9 review of #2558, P2).
    source = TOOL['HOST']
    assert ("docker compose --env-file compose.env -f deploy/hk/compose.yaml '\n"
            "       '-f deploy/hk/compose.local-pg.yaml up -d --no-deps --force-recreate worker") in source
    assert 'start worker, then api' not in source and source.count('+START)') == 1


def test_a_failed_inspect_counts_as_running_and_show_lists_leftover_candidates():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    assert "if r.returncode!=0:return b'No such object' not in r.stderr and b'No such container' not in r.stderr" in main
    assert "return r.stdout.strip()!=b'false'" in main
    assert "LEFTOVER=('.common.env.roster*','.api.env.roster*','.worker.env.roster*')" in main
    assert "leftover=sorted(p.name for g in LEFTOVER for p in R.glob(g))" in main


def test_an_absent_memory_gate_list_stays_absent():
    before = files(gate=None)
    after = HOST['add'](before, NEW)
    assert b'CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON' not in after['common']
    assert HOST['restored'](after, HOST['changed_lines'](before, after)) == before
    assert 'memory_gate' not in HOST['sizes'](before)


def test_a_memory_gate_subset_is_refused_and_restore_gives_the_full_list_back():
    for gate in (DEMO[:1], []):
        with pytest.raises(AssertionError, match='must list every demo subject'):
            HOST['add'](files(gate=gate), NEW)
    with pytest.raises(AssertionError, match='not a list of distinct non-blank names'):
        HOST['add'](files(gate=DEMO + [DEMO[0]]), NEW)
    with pytest.raises(AssertionError, match='already in a memory roster'):
        HOST['add'](files(gate=DEMO + [NEW[0]]), NEW)
    before = files()
    after = HOST['add'](before, NEW)
    saved = HOST['changed_lines'](before, after)
    assert set(saved['common']) == {'CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON', lio_memory_gate.SUBJECTS,
                                    'CJ_SIGNIN_POOL_SUBJECTS_JSON'}
    assert HOST['restored'](after, saved) == before
    assert HOST['sizes'](before)['memory_gate'] == 3 and HOST['sizes'](before)['memory_gate_full'] is True
    assert HOST['sizes'](after)['memory_gate'] == 5 and HOST['sizes'](files(gate=DEMO[:1]))['memory_gate_full'] is False


@pytest.mark.parametrize('raw', ['', '   ', 'not json', '["' + DEMO[0] + '", " "]', '[[1]]', '[1]', '[' * 100000, '{}'])
def test_a_malformed_memory_gate_list_is_refused_and_show_still_reports(raw):
    f = files(gate='raw:' + raw)
    with pytest.raises(AssertionError, match='not a list of distinct non-blank names'):
        HOST['add'](f, NEW)
    with pytest.raises(AssertionError, match='not a list of distinct non-blank names'):
        HOST['templates'](f)
    got = HOST['sizes'](f)
    assert got['memory_gate'] is None and got['memory_gate_full'] is False and got['demo'] == 3 and got['typed_message'] == 5
    # The gate module itself reads every one of these as "off for everybody" (or unusable), never as a list.
    assert HOST['gate_list'](json.dumps(DEMO)) == DEMO


@pytest.mark.parametrize('raw', ['ALL', ' all ', '"all"'])
def test_non_exact_all_memory_gate_list_is_still_refused(raw):
    f = files(gate='raw:' + raw)
    with pytest.raises(AssertionError, match='not a list of distinct non-blank names'):
        HOST['add'](f, NEW)
    with pytest.raises(AssertionError, match='not a list of distinct non-blank names'):
        HOST['templates'](f)
    got = HOST['sizes'](f)
    assert got['memory_gate'] is None and got['memory_gate_full'] is False


def test_memory_gate_all_is_full_and_stays_all_on_add(monkeypatch):
    before = files(gate='raw:all')
    sizes = HOST['sizes'](before)
    assert sizes['memory_gate'] == 'all' and sizes['memory_gate_full'] is True
    after = HOST['add'](before, NEW)
    common = env_of(after['common'])
    assert common[lio_memory_gate.SUBJECTS] == 'all'
    for name, value in {**common, **env_of(after['api']), **env_of(after['worker'])}.items():
        monkeypatch.setenv(name, value)
    from cj_api.local_app import ISSUER, scope_for
    assert all(lio_memory_gate.gate_for(scope_for(ISSUER, s)) for s in DEMO + NEW)
    saved = HOST['changed_lines'](before, after)
    assert lio_memory_gate.SUBJECTS not in saved['common']
    assert HOST['restored'](after, json.loads(json.dumps(saved))) == before


def test_show_reports_any_template_failure_by_class_name_only():
    host = TOOL['HOST']
    assert "except Exception as e:out.update(template=None,why='unreadable: '+type(e).__name__)" in host
    assert "except Exception as e:out.update(sizes='unreadable: '+type(e).__name__)" in host


def test_restore_of_a_probe_from_before_the_gate_target_leaves_the_gate_line_alone():
    """#2558 probes saved only SUBJECTS and DEMO for common.env; restoring one keeps today's gate line as it is."""
    before = files(gate=None)
    after = HOST['add'](before, NEW)
    saved = HOST['changed_lines'](before, after)
    assert set(saved['common']) == {'CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON', 'CJ_SIGNIN_POOL_SUBJECTS_JSON'}
    gate_line = b'CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=' + json.dumps(DEMO + NEW, separators=(',', ':')).encode()
    with_gate = dict(after, common=after['common'].replace(b'CJ_BETA_DB_TARGET', gate_line + b'\nCJ_BETA_DB_TARGET'))
    back = HOST['restored'](with_gate, json.loads(json.dumps(saved)))
    assert gate_line in back['common'] and back['common'].replace(gate_line + b'\n', b'') == before['common']


# #2565 (coordinator 12-08): the formal pool roster in common.env and the plug-in rosters.
from deploy.hk import plugin_roster  # noqa: E402

COHORT = plugin_roster.generate_plugin_subjects()
TAXI, ECB = plugin_roster.PLUGIN_ROSTERS['api']
TRANSLATION, NEARBY, HOTEL, TRANSIT, ROADBOOK, METRO, MENU = plugin_roster.PLUGIN_ROSTERS['worker']
POOL = configuration.SIGNIN_POOL_SUBJECTS


def roster_env(f):
    return {**env_of(f['common']), **env_of(f['api']), **env_of(f['worker'])}


def test_a_later_add_appends_to_the_pool_roster_and_restore_puts_it_back():
    first = HOST['add'](files(), NEW)
    more = ['m4-synthetic-demo-newsubject03']
    later = HOST['add'](first, more)
    assert json.loads(env_of(later['common'])[POOL]) == NEW + more
    assert len(later['common'].split(b'\n')) == len(first['common'].split(b'\n'))  # the line is there already
    saved = HOST['changed_lines'](first, later)
    assert saved['common'][POOL] == json.dumps(NEW, separators=(',', ':'))
    assert HOST['restored'](later, json.loads(json.dumps(saved))) == first
    # What the plug-ins read back: the whole pool, none of it an invitation subject.
    assert plugin_roster.pool_subjects(env_of(later['common'])[POOL]) == frozenset(NEW + more)


@pytest.mark.parametrize('pool,why', ((['m4-synthetic-demo-000000000009'], 'outside the demo roster'),
                                      ([DEMO[0], DEMO[0]], 'not a list of distinct pool subjects'),
                                      ('raw', 'not a list of distinct pool subjects')))
def test_add_refuses_a_pool_roster_it_cannot_trust(pool, why):
    f = files(pool=pool if pool != 'raw' else None)
    if pool == 'raw':
        f['common'] = f['common'].replace(b'CJ_BETA_DB_TARGET', POOL.encode() + b'={"a":1}\nCJ_BETA_DB_TARGET')
    with pytest.raises(AssertionError, match=why):
        HOST['add'](f, NEW)


def test_plugins_appends_the_pool_to_every_plugin_roster_present_and_only_there():
    pool = DEMO[1:]   # pool subjects are demo subjects (add writes both)
    rosters = {TAXI: COHORT, ECB: COHORT[:3], TRANSLATION: COHORT, NEARBY: COHORT[:5] + [pool[0]], TRANSIT: COHORT}
    before = files(pool=pool, plugins=rosters)
    after, added = HOST['plugins'](before)
    assert added == sorted(pool)
    env = roster_env(after)
    assert json.loads(env[TAXI]) == COHORT + pool and json.loads(env[ECB]) == COHORT[:3] + pool
    assert json.loads(env[NEARBY]) == COHORT[:5] + pool  # the one already there is not doubled
    for absent in (HOTEL, ROADBOOK, METRO, MENU):
        assert absent not in env  # a plug-in that is off stays off
    assert after['common'] == before['common']
    for f in ('api', 'worker'):
        other = lambda raw: [x for x in raw.split(b'\n') if x.split(b'=', 1)[0].decode() not in HOST['PLUGINS'][f]]
        assert other(after[f]) == other(before[f]) and len(after[f].split(b'\n')) == len(before[f].split(b'\n'))
    # The image's check (run on the candidates before any write) takes them, as each plug-in's start-up does.
    sizes = {**plugin_roster.check_plugin_rosters('api', env), **plugin_roster.check_plugin_rosters('worker', env)}
    assert sizes == {TAXI: 101, ECB: 5, TRANSLATION: 101, NEARBY: 7, TRANSIT: 101}
    # Restore gives the files back byte for byte; a second run has nothing to add.
    saved = HOST['changed_lines'](before, after)
    assert set(saved) == {'api', 'worker'} and set(saved['api']) == {TAXI, ECB}
    assert HOST['restored'](after, json.loads(json.dumps(saved))) == before
    assert HOST['plugins'](after) == (after, [])
    assert HOST['plugin_sizes'](after) == {TAXI: [101, 2], ECB: [5, 2], TRANSLATION: [101, 2], NEARBY: [7, 2],
                                          TRANSIT: [101, 2]}


def test_before_plugins_runs_the_pool_alone_changes_no_plugin():
    env = roster_env(HOST['add'](files(plugins={TAXI: COHORT, NEARBY: COHORT[:2]}), NEW))
    assert plugin_roster.check_plugin_rosters('api', env) == {TAXI: 99}
    assert plugin_roster.check_plugin_rosters('worker', env) == {NEARBY: 2}


def test_plugins_needs_a_pool_and_a_list_shaped_roster():
    with pytest.raises(AssertionError, match='missing'):
        HOST['plugins'](files(plugins={TAXI: COHORT}))
    with pytest.raises(AssertionError, match='is empty'):
        HOST['plugins'](files(pool=[], plugins={TAXI: COHORT}))
    f = files(pool=DEMO[1:], plugins={TAXI: COHORT})
    f['api'] = f['api'].replace(TAXI.encode() + b'=[', TAXI.encode() + b'={"x":[') + b''
    with pytest.raises(AssertionError, match='not a list of subjects'):
        HOST['plugins'](f)


def test_plugins_refuses_to_pass_the_loader_size_limit():
    big = ['m4-synthetic-demo-%012d' % i for i in range(250)]
    rosters = {k: COHORT for k in plugin_roster.PLUGIN_ROSTERS['worker']}
    with pytest.raises(AssertionError, match='exceed the loader limit'):
        HOST['plugins'](files(demo=big, pool=big, plugins=rosters))


def test_the_image_check_refuses_what_a_plugin_would_refuse():
    env = {POOL: json.dumps(DEMO[1:]), TAXI: json.dumps(COHORT + [DEMO[0]])}  # DEMO[0] is no pool subject
    with pytest.raises(ValueError):
        plugin_roster.check_plugin_rosters('api', env)
    env = {POOL: json.dumps(DEMO[1:]), NEARBY: json.dumps(COHORT[:1] + DEMO[:1])}
    with pytest.raises(ValueError):
        plugin_roster.check_plugin_rosters('worker', env)
    assert plugin_roster.check_plugin_rosters('worker', dict(env, **{NEARBY: json.dumps(COHORT[:1] + DEMO[1:])})) == {
        NEARBY: 3}


def test_plugins_mode_checks_the_image_before_writing():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    assert "pre=precheck(cand,image,('plugins',) if mode=='plugins' else ())" in main
    assert " if sys.argv[2:]==['plugins']:\\n  from deploy.hk.plugin_roster import check_plugin_rosters\\n  check_plugin_rosters(role)\\n" in main
    # A nothing-to-do run and a refused plan end before the write path (and outside its BaseException handler).
    assert main.index('try:planned=plugins(files)') < main.index('    try:\n        if mode==')
    assert 'show' in main and 'out.update(plugins=plugin_sizes(files))' in TOOL['HOST']


# --- #2619: memory-max-bytes N (every run-policy selection's max_bytes; API keeps running, the worker is recreated)

def run_of(raw):
    return HOST['run_policy'](raw)[1]


@pytest.mark.parametrize('gz', (True, False))
def test_memory_max_bytes_changes_only_max_bytes_and_the_worker_loader_reads_it(gz, monkeypatch):
    before = files(gz=gz)
    after = HOST['memory_max_bytes'](before, 4000)
    assert after['common'] == before['common'] and after['api'] == before['api']
    other = lambda raw: [x for x in raw.split(b'\n') if not x.startswith(b'CJ_BETA_MEMORY_RUN_POLICY')]
    assert other(after['worker']) == other(before['worker']) and len(after['worker'].split(b'\n')) == len(before['worker'].split(b'\n'))
    assert ('CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64' in env_of(after['worker'])) is gz
    old, new = run_of(before['worker']), run_of(after['worker'])
    assert {r['max_bytes'] for r in new['selections'].values()} == {4000}
    for r in old['selections'].values():
        r['max_bytes'] = 4000
    assert HOST['canon'](old) == HOST['canon'](new)   # nothing but max_bytes moved, slots included
    for name, value in {**env_of(after['common']), **env_of(after['api']), **env_of(after['worker'])}.items():
        monkeypatch.setenv(name, value)
    run = TypedRuntimeConfiguration.from_bytes(configuration.memory_run_policy_bytes())
    assert {s.max_bytes for s in run.selections.values()} == {4000}
    assert {s.slots for s in run.selections.values()} == {frozenset(SELECTION['slots'])}
    assert HOST['max_bytes_counts'](new) == {'4000': len(PAIR) + len(DEMO)}


def test_memory_max_bytes_restore_gives_the_worker_file_back_byte_for_byte():
    before = files()
    after = HOST['memory_max_bytes'](before, 4000)
    saved = HOST['changed_lines'](before, after)
    assert set(saved) == {'worker'} and set(saved['worker']) == {'CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64'}
    assert HOST['restored'](after, saved) == before


@pytest.mark.parametrize('n', (0, -1, 32769, '4000', 4000.0, True))
def test_memory_max_bytes_stays_inside_the_runtime_bound(n):
    with pytest.raises(AssertionError, match='max_bytes must be 1 to 32768'):
        HOST['memory_max_bytes'](files(), n)


def test_the_bound_is_the_runtime_selection_bound():
    from cj_memory.runtime import Selection
    from cj_memory.domain import InvalidInput
    assert HOST['MEMORY_MAX'] == TOOL['MEMORY_MAX'] == 32768
    Selection('self', frozenset({'x'}), 32768)
    with pytest.raises(InvalidInput):
        Selection('self', frozenset({'x'}), 32769)


def test_memory_max_bytes_refuses_selections_of_another_shape():
    before = files()
    worker = before['worker']
    key, run = HOST['run_policy'](worker)
    next(iter(run['selections'].values()))['extra'] = 1
    broken = dict(before, worker=HOST['with_value'](worker, key, HOST['policy_encode'](key, run)))
    with pytest.raises(AssertionError, match='not subject/slots/max_bytes rows'):
        HOST['memory_max_bytes'](broken, 4000)


def test_show_sizes_report_the_max_bytes_distribution_only():
    out = HOST['sizes'](files())
    assert out['run_max_bytes'] == {'1000': len(PAIR) + len(DEMO)}


def test_memory_mode_keeps_the_api_running_and_recreates_only_a_checked_worker():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    assert "if not MEMORY:assert not running(API_C) and not running(WORKER_C)" in main
    assert "MEMORY=mode=='memory-max-bytes' or (mode=='restore' and arg.startswith('roster-memory-'))" in main
    # worker checked -> image loaders on the candidate -> replace -> recreate the worker alone -> its loader reads the plan
    order = ["if MEMORY:worker_ready(image)", "pre=precheck(cand,image,", "if f in changed:replace(f,new[f],files[f])",
             "report.update(worker_started_at=recreate(written))", "got=seen();report.update(seen=got)",
             "assert got==policy_view(new['worker'])"]
    assert [main.index(x) for x in order] == sorted(main.index(x) for x in order)
    assert "COMPOSE+['up','-d','--no-deps','--force-recreate','worker']" in main and "'api']" not in main
    # A failure after the write puts worker.env back and recreates the worker again.
    assert "if MEMORY and restore.get('worker')=='ok':" in main and main.count('recreate(') == 3
    assert "if list(policy_view(files['worker'])['max_bytes'])==[arg]:" in main
    # The running worker's answer is numbers and a sha256 only.
    assert "out=dict(selections=len(p['selections']),max_bytes=c,sha256=" in main


@pytest.mark.parametrize('argv', (['memory-max-bytes'], ['memory-max-bytes', '0'], ['memory-max-bytes', '32769'],
                                  ['memory-max-bytes', '04000'], ['memory-max-bytes', 'x'], ['memory-max-bytes', '4000', '1'],
                                  ['restore', 'roster-mem-20261208T193000Z-4242']))
def test_wrapper_refuses_a_bad_memory_max_bytes(argv, monkeypatch):
    monkeypatch.setitem(TOOL['main'].__globals__, 'subprocess', None)
    assert TOOL['main'](argv) == 2


def test_wrapper_sends_memory_max_bytes_and_its_restore(monkeypatch):
    seen = {}

    class Done:
        returncode = 0

    class Fake:
        @staticmethod
        def run(argv, input, timeout):
            seen.update(argv=argv)
            return Done()
    monkeypatch.setitem(TOOL['main'].__globals__, 'subprocess', Fake)
    assert TOOL['main'](['memory-max-bytes', '4000']) == 0 and seen['argv'][-2:] == ['memory-max-bytes', '4000']
    assert TOOL['main'](['restore', 'roster-memory-20261209T010000Z-4242']) == 0
    assert TOOL['main'](['readd', 'roster-memory-20261209T010000Z-4242']) == 2


def test_the_running_worker_readback_equals_the_planned_view():
    """#2620 review P3-2: SEEN (run in the worker) and policy_view (the plan) must agree on the same file, or every
    real run would fail its read-back and roll back."""
    import re
    import subprocess
    import sys
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    seen_code = eval(re.search(r"\n    SEEN=(\(.*?\))\n    def seen\(\):", main, re.S).group(1))
    view = re.search(r"\n    def policy_view\(raw\):\n(.*?)\n    files=", main, re.S).group(1)
    namespace = dict(HOST)
    exec('def policy_view(raw):\n' + view, namespace)
    for raw in (files()['worker'], HOST['memory_max_bytes'](files(), 4000)['worker'],
                HOST['memory_max_bytes'](files(gz=False), 32768)['worker']):
        # Only the run-policy line enters the environment (the real loader also wants the whole secret file); what
        # is compared is SEEN's own decoding and counting through configuration.memory_run_policy_bytes.
        line = env_of(raw)
        key = HOST['one_of'](raw, HOST['RUN'])
        patch = ('import os\nimport deploy.hk.configuration as c\n'
                 'c.load_secret_environment=lambda role:os.environ.update({%r:%r})\n' % (key, line[key]))
        out = subprocess.run([sys.executable, '-B', '-c', patch + seen_code], capture_output=True, text=True, timeout=60,
                             env=dict(PYTHONPATH=':'.join(sys.path)), stdin=subprocess.DEVNULL)
        assert out.returncode == 0, out.stderr[-400:]
        assert json.loads(out.stdout.strip().splitlines()[-1]) == namespace['policy_view'](raw)


def test_a_failed_memory_change_reads_the_old_policy_back_after_the_second_recreate():
    main = TOOL['HOST'].split('MAIN=__name__', 1)[1]
    assert "try:back=seen();restore.update(seen=back,seen_ok=back==policy_view(files['worker']))" in main
