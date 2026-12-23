"""Bind the S26 schema step, S26.1, S27.1, or S27.2 app-only stage to its reviewed predecessor."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

CODE = Path(__file__).resolve().parent
# Private state (gates, evidence, logs, tokens) stays outside the repository; see README.md.
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
OPERATOR=CODE / 'hk-operator.py'
S26 = '827ec5dd000541941faaf00e2b8c4c83f13a6c2e'
S26_IMAGE = 'sha256:f86534e119cc86183e872d55b2913297f3fe674f7ca1ab6a3f38dc1e18a9419f'
BUILD_102 = '06160be583e8922613934a6a927a312932270d38'
S27 = '3cfd83eea76c825b3e5323bffae64789d8aa4141'
S27_IMAGE = 'sha256:cb0cfe62a092e7630cda26de8309ccc8c4b9081163eafd35555cf39c777a6ab0'
S27_1 = '4091e65f7f131573dfca5e9edfe4c1dbd2b6d9a2'
S27_1_IMAGE = 'sha256:47bddb14a411b505114bc9bb7e03bb7b428f7a97ee20ebc38685c8b5c2fb76c1'
S27_2 = 'a696e232129c642af0d0f8a8ff35bf3d3978115e'


def check_s261_source(source, previous):
    if previous != S26:
        raise SystemExit('S26.1 requires the reviewed S26 predecessor')
    # The final merge SHA is assigned after review. Limit it to this batch on main.
    history = subprocess.check_output(['git', 'rev-list', '--first-parent', BUILD_102 + '..origin/main'], text=True)
    if source not in history.splitlines():
        raise SystemExit('S26.1 requires a main first-parent commit after Build 102')
    required = {'M\tbackend/cj_api/lio_allergy_offer.py', 'M\tdeploy/hk/manual_test_allocations.py'}
    allowed = required | {
        'M\tbackend/cj_api/tests/test_lio_allergy_offer.py',
        'M\tdeploy/hk/README.md',
        'M\tdeploy/tests/test_manual_test_allocations.py',
        'M\tdeploy/release-tools/s-build53-batch-stage.py',
        'M\tdeploy/release-tools/README.md',
        'M\tdeploy/tests/test_release_tools_step76.py',
        'A\tdeploy/tests/test_release_tools_s261.py',
    }
    changes = subprocess.check_output(['git', 'diff', '--name-status', '--no-renames', BUILD_102, source], text=True)
    if not required <= set(changes.splitlines()) <= allowed:
        raise SystemExit('source outside the S26.1 application batch')


def check_s271_source(source, previous):
    if previous != S27:
        raise SystemExit('S27.1 requires the reviewed S27 predecessor')
    # The final merge SHA is assigned after review. Limit it to this batch on main.
    history = subprocess.check_output(['git', 'rev-list', '--first-parent', S27 + '..origin/main'], text=True)
    if source not in history.splitlines():
        raise SystemExit('S27.1 requires a main first-parent commit after S27')
    required = {'M\tdeploy/hk/configuration.py', 'M\tdeploy/hk/memory_erasure_recover_tool.py'}
    allowed = required | {
        'M\tbackend/cj_api/local_lio_national.py',
        'A\tbackend/cj_api/tests/test_lio_3415_structural_save_guard.py',
        'M\tbackend/runtime_adapter/c0.source.json',
        'A\tdeploy/tests/test_i18n_prose_switch_registration.py',
        'M\tdeploy/tests/test_memory_erasure_recover.py',
        'M\tdeploy/release-tools/s-build53-batch-stage.py',
        'M\tdeploy/release-tools/README.md',
        'A\tdeploy/tests/test_release_tools_s271.py',
        'M\tjt/workbench/server_switches.tsv',
        'M\tjt/workbench/tests/test_server_switches.py',
    }
    changes = subprocess.check_output(['git', 'diff', '--name-status', '--no-renames', S27, source], text=True)
    if not required <= set(changes.splitlines()) <= allowed:
        raise SystemExit('source outside the S27.1 application batch')


def check_s272_source(source, previous):
    if previous != S27_1:
        raise SystemExit('S27.2 requires the reviewed S27.1 predecessor')
    if source != S27_2:
        raise SystemExit('S27.2 requires the reviewed S27.2 target')
    history = subprocess.check_output(['git', 'rev-list', '--first-parent', S27_1 + '..origin/main'], text=True)
    if source not in history.splitlines():
        raise SystemExit('S27.2 requires a main first-parent commit after S27.1')
    migrations = subprocess.check_output(
        ['git', 'diff', '--name-status', '--no-renames', S27_1, source, '--', 'backend/migrations/'],
        text=True,
    )
    if migrations.strip():
        raise SystemExit('S27.2 forbids changes under backend/migrations/')
    required = {
        'M\tbackend/cj_api/lio_harness/turn.py',
        'M\tdeploy/hk/hot_switches.py',
        'M\tdeploy/hk/backup.py',
        'M\tbackend/message/cj_message/lio_safety.py',
        'M\tbackend/runtime_adapter/c0.source.json',
    }
    changes = subprocess.check_output(['git', 'diff', '--name-status', '--no-renames', S27_1, source], text=True)
    if not required <= set(changes.splitlines()):
        raise SystemExit('S27.2 source is missing required backend/deploy changes')


def evidence(source):
    prefix=STATE/('release-20261119-'+source[:8])
    local=json.loads(prefix.with_name(prefix.name+'-evidence.json').read_bytes())
    remote=json.loads(prefix.with_name(prefix.name+'-hk-identity.json').read_bytes())
    proof=prefix.with_name(prefix.name+'-image-proof.stdout').read_bytes()
    assert local['source']==remote['source']==source and remote['local_image']==local['image']
    assert remote['config_equal'] and remote['layers_equal'] and json.loads(proof)==local['local']
    return local,remote['image'],sha256(proof).hexdigest()


def main():
    if sys.flags.optimize:
        raise SystemExit('release checks require Python assertions')
    flag = sys.argv[1:2]
    if flag in (['--s26-1'], ['--s27-1'], ['--s27-2']):
        app_only = flag[0]
        args = sys.argv[2:]
    else:
        app_only = None
        args = sys.argv[1:]
    if len(args) != 4:
        raise SystemExit('expected [--s26-1|--s27-1|--s27-2] PHASE SOURCE PREVIOUS RUN')
    phase, source, previous, run = args
    assert phase in ('stage-permanent','write-gate','readback')
    assert all(re.fullmatch('[a-f0-9]{40}',value) for value in (source,previous)) and source!=previous
    assert re.fullmatch(r'b-smoke-20261118-[2-9][0-9]',run)
    assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==source
    if app_only == '--s26-1':
        if not re.fullmatch(r'b-smoke-20261118-[3-9][0-9]', run):
            raise SystemExit('S26.1 needs a run supported by the full smoke sequence')
        check_s261_source(source, previous)
        authority = 'JT 2026-12-21 Build 102 HK Beta S26.1, #3451 and #3436'
        reason = 'Build 102 Ask Lio and allergy offer, application only, schema 76, preflight and smoke'
    elif app_only == '--s27-1':
        if not re.fullmatch(r'b-smoke-20261118-[3-9][0-9]', run):
            raise SystemExit('S27.1 needs a run supported by the full smoke sequence')
        check_s271_source(source, previous)
        authority = 'JT 2026-12-23 HK Beta S27.1 full-enable, #1702 and #3415'
        reason = 'HK Beta S27.1 application only, schema 77, register 7-lang i18n and memory prose switches plus #3415 save guard, preflight and smoke'
    elif app_only == '--s27-2':
        if not re.fullmatch(r'b-smoke-20261118-[3-9][0-9]', run):
            raise SystemExit('S27.2 needs a run supported by the full smoke sequence')
        check_s272_source(source, previous)
        authority = 'JT 2026-12-23 Build 105 + HK Beta S27.2 upgrade'
        reason = (
            'HK Beta S27.2 application only, schema 77, HARNESS btree chunking (#3546), '
            'auth/checkpoint/redact (#3549), hot-switch validators & backup/alerts (#3548), '
            '7-lang e2e & fail-closed safety (#3558)'
        )
    elif previous != '88ee21d496e924646c2bf73fdfa00e37ed7d6b7f':
        raise SystemExit('S26 requires the reviewed S25.1 predecessor')
    elif source != S26:
        raise SystemExit('the schema step requires the reviewed S26 target')
    else:
        authority = 'JT 2026-12-21 Build 102 HK Beta S26, #3436/7902955122'
        reason = 'Preflight and smoke for the reviewed 72 to 76 step, after backup, rehearsal, review, CI and notice'
    local,image,digest=evidence(source)
    prior,previous_image,_=evidence(previous)
    if local['primary']['source'] != source or prior['primary']['source'] != previous:
        raise SystemExit('primary reviews must match the requested source and predecessor')
    if app_only:
        expected_image, expected_schema, label, prev_label = {
            '--s26-1': (S26_IMAGE, 76, 'S26.1', 'S26'),
            '--s27-1': (S27_IMAGE, 77, 'S27.1', 'S27'),
            '--s27-2': (S27_1_IMAGE, 77, 'S27.2', 'S27.1'),
        }[app_only]
        if previous_image != expected_image or image == previous_image or not re.fullmatch('sha256:[0-9a-f]{64}', image):
            raise SystemExit(f'{label} requires the exact {prev_label} image and a distinct new app image')
        for record in (local, prior):
            if record['local']['schema'] != expected_schema or record['local']['c0'] != 'exact':
                raise SystemExit(f'{label} requires schema {expected_schema} and exact C0')
    ops=runpy.run_path(str(OPERATOR))
    if phase=='write-gate':
        now=datetime.now(timezone.utc)
        raw=json.dumps(dict(local['primary'],image_id=image,previous_source=previous,previous_image_id=previous_image,
           starts_at=now.isoformat(timespec='microseconds'),ends_at=(now+timedelta(minutes=29)).isoformat(timespec='microseconds'),
           authority=authority,reason=reason,
           source_bytes_equal=True,imported_source_bytes_equal=True,hk_image_proof_sha256=digest,
           related_reviews=local['related']),sort_keys=True).encode()
        ops['save'](STATE/(run+'-forward-gate.json'),raw)
        ops['safe_upload'](ops['ROOT']+'/probes/'+run+'/forward-gate.json',raw)
        print(json.dumps({k:json.loads(raw)[k] for k in ('starts_at','ends_at','source','previous_source')}))
        return 0
    driver=ops['main']
    driver.__globals__.update(OLD=previous,OLD_IMAGE=previous_image,NEW=source,NEW_IMAGE=image,
                               WORKTREE=Path.cwd(),GATE_WORKTREE=Path.cwd())
    sys.argv=[sys.argv[0],run,phase]
    if phase=='stage-permanent':
        sys.argv+=['--release-head',source]
    return driver()

if __name__=='__main__':
    raise SystemExit(main())
