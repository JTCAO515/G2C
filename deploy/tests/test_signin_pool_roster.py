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


def files(*, gz=True, spaced=False, demo=DEMO, profile_of=lambda s: PROFILE, gate='full'):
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
                       + ['CJ_BETA_DB_TARGET=hk-local', '']).encode()
    api = '\n'.join(['CJ_SUPABASE_RUNTIME_URI=postgresql://x', 'CJ_BETA_TYPED_MEMORY_POLICY' + suffix + '=' + enc(collection),
                     'CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON=' + dump(everyone), 'CJ_FORMAL_SIGNIN_METHODS=email', '']).encode()
    worker = '\n'.join(['CJ_SUPABASE_RUNTIME_URI=postgresql://y', 'CJ_BETA_MEMORY_RUN_POLICY' + suffix + '=' + enc(run),
                        'CJ_BETA_ASSEMBLY_RUN_CREDENTIAL_SUBJECTS_JSON=' + dump(PAIR), '']).encode()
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
    for f in before:
        b, a = before[f].split(b'\n'), after[f].split(b'\n')
        assert len(a) == len(b)
        assert [x for x, y in zip(b, a) if x != y and x.split(b'=', 1)[0].decode() not in HOST['KEYS'][f]] == []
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
    assert set(saved['common']) == {'CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON', lio_memory_gate.SUBJECTS}
    assert set(saved['api']) == {'CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64', 'CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON'}
    assert set(saved['worker']) == {'CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64'}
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
    assert "mode in('restore','readd')" in main and "again=readd_subjects(json.loads((A/'saved.json').read_text()))" in main
    assert "if mode in('add','readd'):" in main and "B=R/'probes'/('roster-add-'+stamp" in main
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
    with pytest.raises(AssertionError, match='do not share one typed profile'):
        HOST['add'](files(profile_of=lambda s: other if s == DEMO[1] else PROFILE), NEW)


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
                       'subprocess', 'sys', 'zlib', 'datetime', 'pathlib'}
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
    assert main.index("assert not running(API_C) and not running(WORKER_C)") < main.index('pre=precheck(cand,image)') \
        < main.index("if f in changed:replace(f,new[f],files[f])")
    assert "'--network=none','--read-only'" in main and "'--env-file',str(cand['common'])" in main
    assert "Runtime.load('/tmp/roster-check',worker=role=='worker')" in main


@pytest.mark.parametrize('argv', ([], ['add'], ['add', '0'], ['add', '51'], ['add', 'x'], ['show', 'x'],
                                  ['restore'], ['restore', '../x'], ['restore', 'roster-add-20261208T190000Z'],
                                  ['readd'], ['readd', '../x'], ['readd', '2'], ['remove', '1']))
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


def test_rosters_follow_the_configuration_names():
    keys = HOST['KEYS']
    assert keys['common'] == ('CJ_BETA_SUBJECTS_JSON', configuration.DEMO_SUBJECTS, lio_memory_gate.SUBJECTS)
    assert lio_memory_gate.SUBJECTS in configuration.COMMON_ENV_NAMES  # common.env carries it in Hong Kong
    assert set(keys['api']) == {configuration.TYPED_POLICY, configuration.TYPED_POLICY_GZIP, configuration.TYPED_MESSAGE_SUBJECTS}
    assert set(keys['worker']) == {configuration.MEMORY_RUN_POLICY, configuration.MEMORY_RUN_POLICY_GZIP}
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
    assert set(saved['common']) == {'CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON', lio_memory_gate.SUBJECTS}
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


def test_show_reports_any_template_failure_by_class_name_only():
    host = TOOL['HOST']
    assert "except Exception as e:out.update(one_shared_template=False,why='unreadable: '+type(e).__name__)" in host
    assert "except Exception as e:out.update(sizes='unreadable: '+type(e).__name__)" in host


def test_restore_of_a_probe_from_before_the_gate_target_leaves_the_gate_line_alone():
    """#2558 probes saved only SUBJECTS and DEMO for common.env; restoring one keeps today's gate line as it is."""
    before = files(gate=None)
    after = HOST['add'](before, NEW)
    saved = HOST['changed_lines'](before, after)
    assert set(saved['common']) == {'CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON'}
    gate_line = b'CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=' + json.dumps(DEMO + NEW, separators=(',', ':')).encode()
    with_gate = dict(after, common=after['common'].replace(b'CJ_BETA_DB_TARGET', gate_line + b'\nCJ_BETA_DB_TARGET'))
    back = HOST['restored'](with_gate, json.loads(json.dumps(saved)))
    assert gate_line in back['common'] and back['common'].replace(gate_line + b'\n', b'') == before['common']
